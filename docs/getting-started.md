# Getting started

## Starting Vyru
Double-click Vyru.bat. Vyru opens in its own window at 127.0.0.1:8790, which only this PC can reach. Comfy Desktop must be open for pictures and video; Ollama must be running for Gemma.
Only one Vyru runs at a time: starting it again just opens the window of the one already running. To stop Vyru, close its black window.

## Making something
Type what you want on Home, in your own words, and press Plan it. Gemma picks a template, fills in only what you said, and asks about the rest with picture choices. Press You choose on any question to let Gemma decide that part. A value Gemma suggests is marked Gemma's guess until you confirm it. Nothing starts until every question is answered and you press Start.

## Heavy jobs
Videos, renders and big batches are heavy jobs. They never start by themselves: press Start, or Queue for tonight to run them in the overnight window (01:00–07:00 by default). In the morning, the Queue shows what finished, what failed and why, and what waits for you.

## Games come first
When a game starts, Vyru stops at the next safe point, frees the card and shows Paused for game. When the game closes it carries on, or waits for Resume if you set it to ask first. Pause everything in the top bar works any time.

## Card temperature
If the card stays at 85 °C or more for about a minute, Vyru pauses at the next safe point and carries on under 75 °C. Short spikes are ignored. Change the numbers under System → Settings. NVIDIA's own maximum for the RTX 4070 Ti and 4070 Ti Super is 90 °C, where the driver slows the card down.
