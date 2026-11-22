"""Engine room — temperature watch, pause for games, overnight window."""
import datetime as dt
import unittest

from app.engine.games import GameWatch, GpuProcess, parse_process_table
from app.engine.thermal import TemperatureWatch
from app.engine.window import in_window, next_start, parse_hhmm, window_end
from app.standins import FakeSmi


class FakeTime:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class TemperatureWatchTests(unittest.TestCase):
    def setUp(self):
        self.t = FakeTime()
        self.w = TemperatureWatch(85, 75, 60, clock=self.t)

    def feed(self, temp, seconds):
        state = None
        for _ in range(int(seconds)):
            state = self.w.update(temp)
            self.t.t += 1
        return state

    def test_pauses_after_a_minute_hot(self):
        """Card at 85 °C or more for about a minute makes Vyru pause"""
        self.assertEqual(self.feed(86, 30), "warming")
        self.assertIn(self.feed(86, 40), ("pause", "hot"))
        self.assertTrue(self.w.state.hot)

    def test_short_spikes_ignored(self):
        """Short spikes above 85 °C are ignored"""
        for _ in range(10):
            self.feed(88, 20)
            self.feed(80, 5)
        self.assertFalse(self.w.state.hot)
        self.assertEqual(self.w.state.pauses, [])

    def test_resumes_only_under_75(self):
        """After a pause it carries on only once the card is under 75 °C (no switching on and off)"""
        self.feed(87, 70)
        self.assertTrue(self.w.state.hot)
        self.assertEqual(self.feed(80, 30), "hot")
        self.assertEqual(self.w.update(74), "resume")
        self.assertFalse(self.w.state.hot)

    def test_dust_warning_after_repeated_pauses(self):
        """Repeated pauses within a week are flagged as a likely dust or airflow problem"""
        for _ in range(3):
            self.feed(87, 70)
            self.w.update(70)
        self.assertTrue(self.w.dust_warning())

    def test_values_adjustable_and_validated(self):
        """Pause and resume values can be changed, and resume must stay below pause"""
        self.w.configure(83, 72, 45)
        self.assertEqual((self.w.pause_c, self.w.resume_c, self.w.sustain_s), (83, 72, 45))
        with self.assertRaises(ValueError):
            self.w.configure(80, 80, 60)

    def test_suggests_values_from_a_long_session(self):
        """A long real session suggests pause points that stay under NVIDIA's 90 °C maximum"""
        for i in range(600):
            self.w.update(70 + (i % 10) * 0.5)
            self.t.t += 1
        s = self.w.suggest_from_session()
        self.assertLessEqual(s["pause_c"], 87)
        self.assertLess(s["resume_c"], s["pause_c"])

    def test_missing_reading_keeps_state(self):
        """A missing temperature reading doesn't change anything"""
        self.assertEqual(self.w.update(None), "ok")


class GameWatchTests(unittest.TestCase):
    def test_reads_nvidia_smi_process_table(self):
        """Reads the process list from nvidia-smi output"""
        smi = FakeSmi()
        smi.processes = [(4242, "C+G", r"C:\Program Files (x86)\Steam\steamapps\common\Game\game.exe", 3000),
                         (77, "C", r"C:\Users\USER\AppData\Local\Programs\Ollama\ollama.exe", 6000)]
        procs = parse_process_table(smi([]))
        self.assertEqual([p.pid for p in procs], [4242, 77])
        self.assertEqual(procs[0].memory_mb, 3000)

    def test_detects_games_in_known_folders(self):
        """A program from Steam, Epic, Riot or Xbox game folders counts as a game"""
        w = GameWatch()
        for path in (r"C:\Program Files (x86)\Steam\steamapps\common\X\x.exe",
                     r"D:\Epic Games\Fortnite\FortniteClient.exe", r"C:\Riot Games\VALORANT\live\VALORANT.exe",
                     r"C:\XboxGames\Forza\Content\forza.exe"):
            self.assertTrue(w.is_game(GpuProcess(1, "C+G", path)), path)

    def test_never_counts_vyru_helpers(self):
        """Ollama, ComfyUI, Blender, browsers and Vyru itself never count as games"""
        w = GameWatch(own_pids={99})
        for path in (r"C:\x\ollama.exe", r"C:\x\python.exe", r"C:\Program Files\Blender\blender.exe",
                     r"C:\x\msedge.exe"):
            self.assertFalse(w.is_game(GpuProcess(5, "C", path)), path)
        self.assertFalse(w.is_game(GpuProcess(99, "C+G", r"C:\steamapps\common\x.exe")))

    def test_launchers_left_open_are_not_games(self):
        """Steam, Battle.net, Epic, Riot Client, EA app and other launchers in the tray never keep Vyru paused"""
        w = GameWatch()
        for path in (r"C:\Program Files (x86)\Battle.net\Battle.net.exe",
                     r"C:\ProgramData\Battle.net\Agent\Agent.9000\Agent.exe",
                     r"C:\Program Files (x86)\Steam\steam.exe",
                     r"C:\Program Files (x86)\Steam\bin\cef\cef.win7x64\steamwebhelper.exe",
                     r"C:\Program Files (x86)\Epic Games\Launcher\Portal\Binaries\Win64\EpicGamesLauncher.exe",
                     r"C:\Riot Games\Riot Client\RiotClientServices.exe",
                     r"C:\Program Files\Electronic Arts\EA Desktop\EA Desktop\EADesktop.exe",
                     r"C:\Program Files\Rockstar Games\Launcher\Launcher.exe",
                     r"C:\Program Files\WindowsApps\Microsoft.YourPhone_1.0\PhoneExperienceHost.exe"):
            self.assertFalse(w.is_game(GpuProcess(7, "C+G", path)), path)
        self.assertTrue(w.is_game(GpuProcess(8, "C+G", r"C:\Program Files (x86)\Steam\steamapps\common\Made Up\TslGame.exe")))

    def test_your_own_game_list(self):
        """Programs on your own game list count as games"""
        w = GameWatch(extra_games=["MyGame.exe"])
        self.assertTrue(w.is_game(GpuProcess(1, "G", r"D:\Stuff\mygame.exe")))

    def test_marked_not_a_game_wins_and_says_why(self):
        """A program you mark as not a game never counts, even in a game folder; each verdict says why"""
        w = GameWatch(not_games=["Helper.exe"])
        p = GpuProcess(1, "C+G", r"C:\Program Files (x86)\Steam\steamapps\common\X\helper.exe")
        self.assertEqual(w.verdict(p), (False, "you marked it as not a game"))
        self.assertEqual(w.verdict(GpuProcess(2, "C+G", r"C:\Riot Games\VALORANT\live\VALORANT.exe"))[1],
                         "it is in a game folder")


class OvernightWindowTests(unittest.TestCase):
    def test_window_crossing_midnight(self):
        """The 01:00–07:00 window and windows crossing midnight are handled"""
        d = dt.datetime(2026, 11, 21)
        self.assertTrue(in_window(d.replace(hour=3), "01:00", "07:00"))
        self.assertFalse(in_window(d.replace(hour=8), "01:00", "07:00"))
        self.assertTrue(in_window(d.replace(hour=23), "22:00", "06:00"))
        self.assertTrue(in_window(d.replace(hour=2), "22:00", "06:00"))
        self.assertFalse(in_window(d.replace(hour=12), "22:00", "06:00"))

    def test_window_end_and_next_start(self):
        """Vyru knows when the window ends and when the next one starts"""
        d = dt.datetime(2026, 11, 21, 3, 30)
        self.assertEqual(window_end(d, "01:00", "07:00"), d.replace(hour=7, minute=0))
        self.assertEqual(next_start(d.replace(hour=12), "01:00"), dt.datetime(2026, 11, 22, 1, 0))

    def test_bad_time_refused(self):
        """A badly written time is refused with a plain message"""
        with self.assertRaises(ValueError):
            parse_hhmm("1 am")


if __name__ == "__main__":
    unittest.main()
