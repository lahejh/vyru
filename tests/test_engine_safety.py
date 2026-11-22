"""Engine room — temperature watch, pause for games, overnight window."""
import datetime as dt
import unittest

from app.engine.games import GameWatch, GpuProcess, parse_process_table
from app.engine.gpu import GpuMonitor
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

    def watch_play(self, w, proc, full_screen=True, sm=85, times=2):
        smi = FakeSmi()
        smi.play(proc.pid, proc.kind, proc.path, full_screen=full_screen, sm=sm)
        mon = GpuMonitor(smi)
        found = []
        for _ in range(times):
            found = w.games([proc], mon)
        return found

    def test_a_program_played_in_front_counts_wherever_it_lives(self):
        """No list of game folders: a program in front, full screen and drawing hard, seen twice in a row, is a
        game (wherever it is installed), and stays one when you alt-tab out of it"""
        remembered = []
        w = GameWatch(remember=remembered.append)
        p = GpuProcess(4242, "C+G", r"D:\Somewhere\Made Up Game\bin\madeup.exe")
        self.assertEqual(self.watch_play(w, p, times=1), [])          # once could be a loading-screen blip
        self.assertEqual(self.watch_play(w, p, times=1), [p])
        self.assertEqual(remembered, ["madeup.exe"])
        self.assertTrue(w.is_game(p))                                  # in the background now: still a game
        self.assertIn("saw it being played", w.verdict(p)[1])

    def test_windowed_needs_to_draw_harder(self):
        """In a window, only drawing very hard counts (a 3D tool or a video in a window doesn't)"""
        p = GpuProcess(5, "C+G", r"D:\x\windowed.exe")
        self.assertEqual(self.watch_play(GameWatch(), p, full_screen=False, sm=40), [])
        self.assertEqual(self.watch_play(GameWatch(), p, full_screen=False, sm=75), [p])
        self.assertEqual(self.watch_play(GameWatch(), p, full_screen=True, sm=10), [])   # a full-screen film

    def test_never_counts_vyru_helpers(self):
        """Ollama, ComfyUI, Blender, browsers and Vyru itself never count as games, even played full screen"""
        for path in (r"C:\x\ollama.exe", r"C:\x\python.exe", r"C:\Program Files\Blender\blender.exe",
                     r"C:\x\msedge.exe"):
            self.assertEqual(self.watch_play(GameWatch(), GpuProcess(5, "C+G", path)), [], path)
        self.assertEqual(self.watch_play(GameWatch(own_pids={99}), GpuProcess(99, "C+G", r"C:\x\x.exe")), [])

    def test_launchers_left_open_are_not_games(self):
        """A launcher in the tray (on the card but not in front, not drawing) never keeps Vyru paused"""
        smi = FakeSmi()
        smi.processes = [(7, "C+G", r"C:\Program Files (x86)\Steam\steam.exe", 300),
                         (8, "C+G", r"C:\Program Files (x86)\Battle.net\Battle.net.exe", 200)]
        mon = GpuMonitor(smi)
        procs = mon.processes()
        w = GameWatch()
        for _ in range(3):
            self.assertEqual(w.games(procs, mon), [])

    def test_your_own_game_list(self):
        """Programs on your own game list count as games straight away"""
        w = GameWatch(extra_games=["MyGame.exe"])
        self.assertTrue(w.is_game(GpuProcess(1, "G", r"D:\Stuff\mygame.exe")))

    def test_marked_not_a_game_wins_and_says_why(self):
        """A program you mark as not a game never counts, even when Vyru saw it played; each verdict says why"""
        w = GameWatch(not_games=["Helper.exe"], seen=["helper.exe", "other.exe"])
        p = GpuProcess(1, "C+G", r"D:\x\helper.exe")
        self.assertEqual(w.verdict(p), (False, "you marked it as not a game"))
        self.assertEqual(self.watch_play(w, p), [])
        self.assertTrue(w.verdict(GpuProcess(2, "C+G", r"D:\x\other.exe"))[0])

    def test_reads_how_hard_each_program_draws(self):
        smi = FakeSmi()
        smi.play(31, "C+G", r"D:\x\madeup.exe", sm=72)
        self.assertEqual(GpuMonitor(smi).usage(), {31: 72})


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
