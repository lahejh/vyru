# Getting started

## Starting Vyru
Double-click Vyru.bat. Vyru opens in its own window at 127.0.0.1:8790, which only this PC can reach. Comfy Desktop must be open for pictures and video; Ollama must be running for Gemma.
Only one Vyru runs at a time: starting it again just opens the window of the one already running. To stop Vyru, close its black window.

## Making something
Type what you want on Home, in your own words, and press Plan it. Gemma picks a template, fills in only what you said, and asks about the rest with picture choices. Press You choose on any question to let Gemma decide that part. A value Gemma suggests is marked Gemma's guess until you confirm it. Nothing starts until every question is answered and you press Start.

## Long jobs and Tonight
Videos, renders, webtoons and big batches are long ("heavy") jobs. They never start by themselves: press Start now, or Tonight to let them wait for the overnight window (01:00–07:00 by default, set under System → Your settings). A job that is already running can be moved to tonight from the Queue. In the morning, the Queue shows what finished, what failed and why, and what waits for you.

## Games come first
When a game starts, Vyru stops at the next safe point, frees the graphics card and shows "Paused: a game is running" in the top bar; the Pause everything button turns into Resume. When the game closes it carries on, or waits for Resume if you set it to ask first. Pause everything works any time.
System → Games lists the programs on the graphics card and says whether each counts as a game and why. Mark a program as a game or as not a game if Vyru gets it wrong. Pause for games can also be switched off there (then a game and a big job may fight over the card's memory).

## Card temperature
If the card stays at 85 °C or more for about a minute, Vyru pauses at the next safe point and carries on under 75 °C. Short spikes are ignored. Change the numbers under System → Settings. NVIDIA's own maximum for the RTX 4070 Ti and 4070 Ti Super is 90 °C, where the driver slows the card down.

## Where your files are
Everything you make is in the Library (Vyru's own folder, C:\Vyru\library). Projects keep their story, chapters and webtoon strips in their own folder; "Open the folder" buttons show them in Windows.

## Simple and Advanced
Simple shows what you need. Advanced (top bar) also shows temperatures, folders, model file names, recipes with seeds, LoRA training and the self-check.
