# A talking face for Margaret (work in progress)

An experiment: a 3D Margaret who speaks in the browser, with lip sync, moods and blinking. **It isn't part of the live site yet.** For now she says five recorded lines on a test page.

![Margaret as a 3D character with white hair, round glasses and a purple cardigan, looking wary, annoyed, sad, unsure and warm](moods.jpg)

**[Watch her say all five lines, with sound (34 seconds)](https://cdn.jsdelivr.net/gh/sachinmehan3/margaret@main/docs/talking-face.mp4)**

## Try it

```
cd talking-face
python -m http.server 8130
```

Then open http://127.0.0.1:8130 and pick a line. The Interrupt button stops her voice and mouth together. The page needs the internet the first time, for the two drawing libraries.

## How it works

```text
her words --> sounds --> matched to the recording --> lips and jaw move
her mood  --> brows, eyelids and mouth corners
```

- **No AI model moves her lips.** We always know Margaret's words before she speaks, so the page looks up how each word sounds, finds when each sound happens in the recording, and moves her mouth to match. Working out a line takes under 0.1 seconds.
- **The rules come from research.** From [JALI](https://www.dgp.toronto.edu/~elf/jali.html): lips must shut on m, b and p, and round early for "oo". Neighbouring sounds blend into each other.
- **Her eyelids carry the mood.** Wary narrows them, annoyed slants them, sad makes them droop, and warm raises the lower lids.
- **She is drawn in the visitor's browser,** so there is no graphics server to pay for. Her file is 7 MB.

| File | What it does |
|---|---|
| `lips.js` | Turns words into sounds, and sounds into mouth shapes |
| `timing.js` | Finds when each sound happens in the recording |
| `index.html` | The test page, her moods and her eyelids |
| `model/` | The scripts that gave the 3D model its face shapes, skeleton, clothes and glasses |

## What was checked

- Against a speech-to-text tool's timings, 64 words were typically 0.06 seconds apart. Six were more than 0.15 seconds apart.
- NVIDIA's Audio2Face was tried on the same lines. The difference was small, and these rules need no graphics server.
- It draws about 120 pictures a second on a laptop's built-in graphics.

## Known limits

- It only knows the 49 words in these five lines, and it was tuned on them. Real conversation needs a full pronunciation dictionary, and a guess for words that aren't in it.
- Whether the lips look right was judged by eye, by one person.
- Her trust score doesn't choose her mood here yet.

## Next

Connect her to the real conversation, with her trust score choosing the mood.

## Rebuilding the model

Download the original model below, then run these in order. Steps 1 and 4 run inside Blender 5.2.

```
blender -b old_female.blend -P model/1_export.py
python model/2_colours.py path/to/textures
python model/3_shapes.py
blender -b old_female.blend -P model/4_build.py
```

## Credits and licences

- **Her 3D model** is adapted from [Cartoon Base Mesh Old Female](https://sketchfab.com/3d-models/cartoon-base-mesh-old-female-free-3d-model-b75f48a4163942188e09311a1ccec0ad) by Lorry Creative, under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Changed: face shapes, skeleton, colours, clothes and glasses. **`margaret.glb` is for non-commercial use only,** so a real product would need a different character.
- [TalkingHead](https://github.com/met4citizen/TalkingHead) (MIT) and three.js (MIT) draw her. The skeleton layout follows TalkingHead's CC0 sample character.
- Pronunciations come from the CMU Pronouncing Dictionary.
- The other faces in the menu are TalkingHead's samples, loaded from its site and not stored here. Two of them (Avaturn and Ready Player Me) are for non-commercial use only.
- The voice is Orpheus, the same as in the main app.
