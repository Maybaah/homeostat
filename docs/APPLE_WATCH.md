# Apple Watch as a sense: design note

Status: design only. A watchOS app cannot be built or tested on the Windows machine this project runs on (no Xcode).
Until it exists, the wearer's iPhone can run the `/node` page and act as a microphone node (README, "Extra microphones").

## What a watchOS companion would add

- **A moving microphone node.** The watch is always in the wearer's room, so its detections carry the room the presence
  fusion believes the wearer is in, and the multi-microphone fusion (`audio.fusion`) gets a node that follows people
  instead of standing on a shelf.
- **Fall detection with two kinds of evidence.** The accelerometer's impact-plus-stillness pattern fused with the
  `impact` sound class from a nearby node: two independent signals within the 1.5 s fusion window are far stronger than
  either alone, and the sound gives the room.
- **Comfort inputs.** Heart rate and the nightly wrist temperature deviation as personal context for the comfort model
  (a raised heart rate after cycling home means "too warm" for a while, without the person saying so).
- **Identity for presence.** The watch is a personal BLE beacon already (`ava-watch` in the BLE scanner config); the
  app would add an explicit "this is Ava" to every reading it sends.

## What it takes

- A watchOS app in Swift (SwiftUI) with an iPhone companion for setup. Microphone access while the screen is off needs
  an active session: a workout session (`HKWorkoutSession`) or an extended runtime session (`WKExtendedRuntimeSession`,
  for example the "self care" or "mindfulness" types). Without one, recording stops when the wrist drops.
- The same YAMNet front end plus the home-event head converted to Core ML (`coremltools` from the ONNX/TF export in
  `ml/audio`), run on 0.96 s log-mel patches as in the browser.
- Posting to the existing contracts, nothing new on the engine side:

```http
POST /engine/hardware/register
{"id": "ava-watch", "kind": "microphone", "label": "Ava's watch", "firmware": "watchOS node", "capabilities": ["audio-level", "sound-events", "accelerometer", "heart-rate"]}

POST /engine/audio/nodes/heartbeat            (every 3 s while a session is active)
{"nodeId": "ava-watch", "nodeName": "Ava's watch", "levelDb": -41.5}

POST /engine/audio/event
{"label": "impact", "classId": "impact", "confidence": 0.81, "nodeId": "ava-watch", "nodeName": "Ava's watch", "levelDb": -18.0, "t": 1764914400000}

POST /engine/hardware/ingest/ble              (the watch reporting itself as seen, for presence)
{"device": "ava-watch", "readings": [{"beacon": "ava-watch", "rssi": -45}]}
```

  The node's room comes from its hardware device, so for a worn node the app would PATCH
  `/engine/hardware/devices/ava-watch {"room": ...}` with the belief it gets from `GET /engine/state`, or omit the room
  and let the engine fall back to the wearer's believed room. Heart rate and wrist temperature need a new reading kind
  (`/engine/hardware/ingest/vitals`) that does not exist yet.
- A Mac with Xcode, an Apple Developer account (paid, for on-device installation beyond 7-day free provisioning and
  for HealthKit entitlements), and a paired watch for testing.

## Platform limits

- **Background microphone.** watchOS gives third-party apps the microphone only in the foreground or inside an active
  workout or extended runtime session; sessions have time limits (an hour for most extended runtime types) and the
  system can end them. Always-on listening all day is not possible.
- **Battery.** Continuous capture plus a neural network every 0.5 s is expensive on a watch; a realistic design listens
  in bursts (for example after an accelerometer trigger) or only during a session the wearer starts.
- **The recording indicator.** watchOS shows the orange microphone indicator whenever the app records; it cannot and
  should not be hidden. It is also the honest signal to the wearer and to others in the room.
- **HealthKit has no audio.** HealthKit exposes environmental sound level in dB (`environmentalAudioExposure`), not
  audio. A HealthKit-only integration (no app on the watch) could send loudness, heart rate and wrist temperature, but
  never a sound class.
- Privacy is unchanged: as with `/node`, audio stays on the device and only a label, a confidence and a loudness figure
  are sent.
