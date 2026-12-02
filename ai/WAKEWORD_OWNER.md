# Wake word "R2T4" without Picovoice: owner plan

1. The phone will answer to "R2T4" with our own small model. No account, no key, no fee. It runs on the phone, offline.
2. The Picovoice key field goes away once the new one works. The mic button keeps working the whole time.
3. We train the model on computer-made voices plus lots of TV, film and YouTube-style speech, so the TV should not wake it. We do the training on the Mac Studio, not on p100.
4. What you do (optional, but it helps): say "R2T4" about 20 times into the phone in the app, a few near, a few from the sofa, some with the TV on. We first use them only to test the model; later they can make it fit your voice better.
5. What you do (needed once): leave the phone on the sofa listening for about 3 hours while the TV plays your usual shows. We use that recording to count false triggers.
6. You test the first build for a day. If it wakes up too often or too rarely, you move one Sensitivity slider.
7. If this model fails our test (more than 1 false trigger per 2 hours of TV, or it misses more than 1 in 4 of your clips with the TV on), we switch to the fallback engine (sherpa-onnx) and tell you.
8. It is done when: it hears you from the sofa with the TV on, it has at most 1 false trigger per 2 hours of TV, the battery cost is small, and Picovoice is gone from the app.
