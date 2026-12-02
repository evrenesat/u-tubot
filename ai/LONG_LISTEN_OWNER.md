# Speech-start screen context and long listening: owner plan

1. First release: when you ask something, the phone notes when you STARTED talking. The answer is about what the TV showed then, not when you finished. For a video or film it uses the video and the position at that moment.
2. Every answer on the phone page shows "About: ..." so you can see what it thought you meant.
3. Second release: the TV also reports every menu item you can see (titles, rows, what is in focus), so menu questions know the whole list. No screenshot.
4. Third release: long listening. You say a start phrase, talk as long as you want (up to 2 hours, screen off, power bank fine), then say a stop phrase. A tap on the phone also stops it, and Cancel throws it all away.
5. When you stop, the server turns the transcript into cards: questions, research requests, notes, tasks. Each card knows what the TV showed when you said it. Research starts by itself; notes go to the page and the inbox.
6. If a talk ends any other way (timeout, full disk, app restart), the cards wait for your tap before any work starts. A false start word can never start work.
7. The phone records and skips silence on the phone, and sends short pieces during the talk. The server keeps the text of long talks for 30 days, never the audio. The ask phrase and push-to-talk stay as they are.
8. Phrases for now: start "hey mycroft", stop "hey rhasspy" (ready-made). Later "hey notebook" and "notebook done". You can rename them any time with the training tool.
9. Later, not now: live transcription while you talk, and "on the TV now" marks inside a long talk.
10. Done when: answers match the screen at speech start on the XCover7 (18 of 20 trials) and show it. A 5-minute talk with the TV on gives correct cards and at most 1 card from TV speech per 5 minutes. With the TV on and nobody talking for 4 hours, no session starts work.
