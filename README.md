# A visit to Margaret

> **This branch is a newer version, with a 3D Margaret and a new design.** The version submitted for review is on the [`main` branch](https://github.com/sachinmehan3/margaret/tree/main) and at the second link below. The demo video and the note describe that one.

**[Talk to the 3D Margaret: margaret-5won.onrender.com](https://margaret-5won.onrender.com)**

**[Visit the submitted version: margaret-0gdw.onrender.com](https://margaret-0gdw.onrender.com)**

**[Watch the 3-minute demo video](https://drive.google.com/file/d/1s0dTJAbcW6G9w0uC2T7WzRxDoJdCnLup/view?usp=sharing)**

No sign-up or key needed. The first load can take a minute, because it runs on a free server. It sounds best in Microsoft Edge or Chrome, with a microphone.

A voice role-play for aged care students. Margaret is a fictional 82-year-old with mild memory loss who doesn't want a shower. You knock on her door, talk to her out loud, and get short feedback on communication, consent and dignity.

![A 3D Margaret with white hair, round glasses and a purple cardigan, looking sad as she says she slipped in the shower last winter. A bar below her shows that she trusts the student](docs/visit-3d.webp)

Margaret isn't real, and no real student or resident data was used to build or test this.

The [one-page note](docs/Sachin_Mehan_Margaret_Note.pdf) covers the design choices, test results, limitations, cost per visit and next steps.

## What happens in a visit

- **A bar shows how much she trusts you.** It grows when you are patient and shrinks when you push, and it shows words such as Wary instead of a score.
- **Her words appear as she says them.** The voice service doesn't give word timings, so the page works them out from the pauses in the sound. On 3 new lines (47 words), each word appeared within 0.1 seconds of being spoken on average, and 0.32 at worst. If she is interrupted, only the words the student heard stay on the page and in her memory.
- **Her face changes too.** She can look wary, annoyed, warm, sad or unsure. Simple rules pick the look from her trust, her memory lapses and her own words, so it needs no extra AI call.
- **She has a private reason for refusing.** There are four, one is picked for each visit, and she only shares it with someone she trusts. A returning student has to listen again.
- **She can still say no.** Respecting that is a good outcome. The feedback never treats a shower as winning.
- **If the student is genuinely upset, the role-play stops.** A different voice says so and directs them to their trainer. They get support, not a critique. An "I need to stop" button does the same without relying on AI.

## Her 3D face, made without a paid service

[![The 3D Margaret, first wary, then warm, with captions as she speaks](docs/talking-face.webp)](https://cdn.jsdelivr.net/gh/sachinmehan3/margaret@main/docs/talking-face.mp4)

**[Watch her five moods with sound (34 seconds)](https://cdn.jsdelivr.net/gh/sachinmehan3/margaret@main/docs/talking-face.mp4)**

Hosted avatar services charge by the minute. When checked on 25 December 2026, extra minutes cost US$0.095 at [LiveAvatar](https://www.liveavatar.com/pricing) and US$0.16 at [Anam](https://anam.ai/pricing), for the face alone. This one is drawn in the visitor's own browser with free tools, so it costs nothing per minute and needs no graphics server.

### How it was made

1. **The character.** It started as a free cartoon model with no face controls, no skeleton and no clothes for the part. Scripts running in Blender gave her 47 face shapes, a 67-bone skeleton, white hair, round glasses, a cream blouse and a knitted cardigan, to match the drawings from the first version.
2. **The lips.** No AI model moves them. The server looks up how each word sounds in a dictionary of about 125,000 words, and guesses the rest from their spelling. The page finds when each sound happens in her voice, then shapes her mouth using rules from published lip sync research. Lips shut on m, b and p, and round early for "oo".
3. **The moods.** Most of the feeling is in her eyelids. Wary narrows them, annoyed slants them, sad makes them droop, and warm raises the lower lids.
4. **The conversation.** Her trust and her own words choose the mood, and her mouth stops when the student interrupts. In a scripted visit, working out her lips added about 0.04 seconds at most before she spoke.
5. **The fallbacks.** The browser's own voice moves her lips too, with looser timing. If 3D can't run, five drawings take over, and the visit carries on. The drawings were made with Gemini and show no real person.

### What was tried and not used

| Option | Why not |
|---|---|
| Photo-realistic talking heads (Ampixa, MuseTalk), judged from their demos and published speeds | They looked uncanny or mostly moved the lips, and they need a graphics chip |
| HeadAudio, which guesses mouth shapes from sound alone | It rarely heard open vowels in this voice, so her jaw looked clenched |
| NVIDIA Audio2Face, run on a laptop with the same five lines | The difference was small, it needs a graphics server, and these rules were preferred by eye |
| A more realistic 3D face | A cartoon doesn't pretend to be human, so small mistakes are easier to forgive |

She downloads about 2.8 MB the first time. [More on the lip sync, with a test page and the model scripts](talking-face).

**Credits.** Her model is adapted from [Cartoon Base Mesh Old Female](https://sketchfab.com/3d-models/cartoon-base-mesh-old-female-free-3d-model-b75f48a4163942188e09311a1ccec0ad) by Lorry Creative, under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). It is for non-commercial use only, so a real product would need a different character. [TalkingHead](https://github.com/met4citizen/TalkingHead) and [three.js](https://threejs.org) draw her, the lip rules come from [JALI](https://www.dgp.toronto.edu/~elf/jali.html), and the pronunciations come from the CMU Pronouncing Dictionary.

## Speed and cost

Her words are usually ready in about a second, and her voice follows one to two seconds later. A visit would cost about 4 Australian cents on paid plans, and half of that is her voice. The 3D face adds nothing to it. The [note](docs/Sachin_Mehan_Margaret_Note.pdf) has the breakdown.

## How it works

```text
student speaks
  |-- safety check ---|
  |-- manner check ---|--> trust score --> Margaret answers, or the role-play stops
  |-- draft reply ----|
```

| Part | What it does | File |
|---|---|---|
| Safety check | Decides whether the student, not Margaret, is distressed. Runs before anything is said. | `app/watcher.py` |
| Manner check | Labels how the student spoke. Each label must quote the student's words, and code checks the quote. | `app/watcher.py` |
| Trust | Plain arithmetic, so it is testable and gives the same result every time. | `app/trust.py` |
| Margaret | Her character. She isn't given her secret until trust is high, so she can't let it slip early. | `app/persona.py` |
| Coach | Writes the feedback. Quotes the student never said are thrown away. | `app/coach.py` |
| Session | Runs one visit: early drafts, interruptions and memory. | `app/session.py` |
| Lips | Looks up how each word sounds, then times it to her voice. | `app/sounds.py`, `static/lips.js`, `static/timing.js` |
| Face | Draws her, with her moods and eyelids. | `static/face.js` |

Her voice is Orpheus on Groq (`app/mouth.py`), sent as one clip per reply and only after the safety check passes. If it fails or the day's allowance is low, the browser's own voice reads the same words. Speech recognition comes from the browser in Chrome and Edge. Safari and Firefox can't be relied on for that, so there the page records the student while they hold the button and Whisper on Groq turns it into text, with Voxtral on Bedrock covering for it (`app/ear.py`). Her reply is drafted while the checks run, and nothing reaches the student until the safety check has passed.

## How it was tested

| Test | Result |
|---|---|
| 38 hand-labelled lines, safety check | 0 of 14 distressed lines missed, 0 of 24 false alarms |
| 313 lines written by other AI models and not used for tuning | Danger noticed in 24 of 24. Clear distress in 22 of 24. 6 false alarms in 217 ordinary, rude or silly lines |
| The same set, students **hiding** their distress | 2 of 24 noticed |
| 51 labelled lines, feedback labels | 49 fully right. These lines were used for tuning, so expect less on new ones |
| 12 AI students with very different manners, 96 replies | 2 small faults found by an AI judge, such as sounding like a teacher |
| AI students who didn't know her reason | 41 of 48 kind ones learned it, and 0 of 8 who pushed |

Gemini also played five students using only the web page. Its full, unedited report is in [`gemini_visits`](gemini_visits), with what was fixed because of it.

The tests that need no key run with `pytest`. The ones that call a model are in `evals`, for example `python -m evals.run_lines`.

## Known limits

- The 3D face was tested in Edge at laptop, tablet and phone sizes, but not yet in Safari, in Firefox or on a real phone.
- It only sees words. A student who hides how they feel will probably not be noticed, which is why the stop button is always there.
- The feedback is written by AI and can get details wrong. It should support a trainer, not replace one, and never decide a pass or fail.
- Most testing used text and AI-played students. It needs testing with real students and trainers.
- Groq's free plan allows 3,600 spoken letters a day, or about 6 visits. After that Margaret uses the browser's voice, which sounds different on each computer. Orpheus has no Australian or older voice.
- If no AI can check a line for distress, Margaret doesn't answer it. The app says so, asks if the student is okay, and checks that line again with their next one.
- The Gemini backup is on Google's free plan, so Google may use the text to improve its products. Use a paid plan with real students.
- Speech always goes to an online service to become text: the browser's own in Chrome and Edge, or Groq and Bedrock elsewhere. Recording adds about a second. It was tested in Brave, and in Edge set up to behave like Safari and Firefox, but not yet on a real Mac.

## Run it

```bash
pip install -r requirements.txt
cp .env.example .env      # add a provider address, key and model
uvicorn app.server:app
```

Then open http://127.0.0.1:8000. On Windows, `start.bat` does the last step and opens the page on port 8123.

Any provider with an OpenAI-compatible API should work. The demo uses Mistral Large 3 on Amazon Bedrock, and moves to Gemini, then Groq, if that stops answering or is too slow. Visitors can also use their own key in Settings (OpenAI, Claude, Gemini, Groq, Grok, OpenRouter or Bedrock). It stays in memory for that visit and is never saved or logged. So far only Bedrock, Gemini and Groq have been tested with real keys.

To host it on Render, [deploy from this repository](https://render.com/deploy?repo=https://github.com/sachinmehan3/margaret). `render.yaml` holds the setup, and Render asks for the keys.

Built with the help of AI coding assistants.
