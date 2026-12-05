# Decisions: Senses and Hears views

- One shared column grid for the three lanes with a single header row (Raw signal, Model, Inference, What it means): the lanes read as a table of pipelines and the eye compares stages down a column. The `Pipeline` primitive has fixed tracks per lane, so the lanes use their own grid in `views/senses/Lane.tsx`.
- CSI heatmap draws whole inference windows as blocks, newest on the right, sliding in over the arrival interval: twin windows are spliced recordings, not a continuous stream, so drawing them as one continuous signal would be false. Each window is scaled to its own min and max because the contract does not normalise amplitude and datasets differ in units.
- The Wi-Fi lane follows the selected person: it switches to their believed room when that room has a CSI link, and again whenever they move. A manual room choice holds until the person moves.
- Pose is drawn on the hatch texture with a dashed edge and its own synthetic badge whenever `pose.kind` is `prior`; the breathing row appears only when the engine sends `inference.breathing` and carries its own source badge.
- Power lane lists at most four appliances (selected, then running, then the rest) and plots one at a time, estimate solid in the electricity hue and twin truth dashed in ink. More than four do not fit a lane at 1440x900.
- "Kettle on, so someone is in the kitchen" is shown only for appliances the presence plugin treats as person-implying (list from docs/API.md); the fridge says nobody is needed.
- Sound lane spectrogram: the twin sends events, not audio, so on a twin sound the lane draws the log-mel of a bundled FSD50K clip of the same class, labelled "Example clip" with a dataset badge whose note says the twin's own clip is not sent to the page. With the microphone on it shows the live microphone instead.
- Fusion panel is a matrix: rows are Fused plus the six methods, columns are rooms plus Out, cell opacity is probability in the selected person's hue, the twin's actual room is a hollow ring on the column header. Full room names do not fit, so headers are three-letter codes with tooltips.
- The accuracy table is read at runtime from `GET /engine/presence/card` (retried every 20 s while empty): the fused row is the one named hybrid or default, else the row with the most methods; the single-method rows follow, sorted by accuracy. Nothing is hard-coded.
- Triggers sit in the view header: Kettle (`appliance` kettle, 180 s, kitchen), Tap (`water`, kitchen, 60 s), Door slam (`sound` door_slam, hall), Fall (`fall` for the selected person).
- One audio session for both views (`views/hears/audioSession.ts`): the microphone keeps running when the jury moves between Hears and Senses.
- Detections are posted as `{label, classId, confidence, room, fewShot}` only. The AudioSet top-k stays on the page so the privacy statement ("a label and a confidence, nothing else") is literally true.
- The laptop's room defaults to the kitchen (the spec's leak beat) and is remembered in localStorage.
- Model loading progress is measured by passing our own `fetchBytes` to the audio library and counting bytes of the model files.
- With the microphone off the spectrogram panel offers `Enable microphone` and `Or play running water`; after a clip has played the picture stays and the microphone button moves to the panel header, so the view is alive in one click.
- Sample buttons are one per class and cycle through that class's clips. The panel states that the clips were picked among clips the model gets right and shows the measured clip macro-F1 from the module card.
- "One microphone instead of 10 sensors": ten sensor tiles plus one for taught sounds; a tile lights when its home-event kind appears in the engine's audio events (twin or this tab) or in local detections.
- Teach-a-sound records five 3 s clips from the running microphone, then calls `teach()`; it needs the microphone, so the button is disabled with a reason when it is off.
