# Open-source wake word for the phone: owner plan

1. The first new build has no Picovoice code, no key field and no account. The phone listens with an open-source model that runs on the phone, offline.
2. It starts with the ready-made word "hey jarvis", so the new engine is proven before we train anything.
3. After that, one command trains any word you choose (it does not have to be R2T4). It builds fake voices, TV-like noise and look-alike words, and refuses to finish if the false-trigger test fails.
4. The server hands the new word to the phone. No reinstall, and the old word keeps working if the download fails.
5. You record nothing. Optional, once: say the new word about 10 times so we get a real-voice number.
6. You use the build for a day. The app counts how often it woke up wrongly (a prompt cancelled or empty). A Sensitivity slider is there if it needs tuning.
7. If the model fails the test, we switch to the fallback engine (sherpa-onnx) and tell you.
8. Done when: Picovoice is gone, the word works from the sofa with the TV on, at most 1 wrong wake-up per 2 hours, and the battery cost is small.
