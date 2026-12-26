# Reels Helper

A bot that turns photos and videos from a Telegram channel into two Instagram Reels a day. It runs on GitHub Actions. `python -m reelsbot` lists its commands; settings are in `config.yaml`; keys are only in GitHub Secrets.

If the user asks to install or set up the bot ("орнат", "установи"), follow the steps below. The user is usually an SMM specialist, not a programmer. Speak their language (Kazakh or Russian), give one small step at a time, name the exact button, and wait until they say it is done. Do yourself everything that does not need their account, money or keys.

## Rules

- Never ask for a key in the chat, and never print, read back or store one in a file. If the user pastes a key into the chat, tell them to replace it with a new one.
- The user signs in, pays, and pastes keys themselves.
- Keep the GitHub repository private: the run history and captions in it are the user's business data.
- Write into `facts` only what the user told you. The bot repeats them in advertising. Never fill a gap with a guess.
- Say what a step costs before the user pays or before you start a run that spends money.

## Setup

### 1. The business

Ask about the business in a few short questions, then fill `config.yaml`: what they sell, who buys, what may be shown, what the video should invite people to do, company name, terms (guarantee, prices, delivery, payment), phone per city, address, brand colour, video topics. Suggest 8 to 12 topics yourself and let them correct the list. No text `ТОЛТЫРЫҢЫЗ` may remain; the bot refuses to run while it does. Show the finished facts, phones and cities, and get a yes.

With one city: `cities: []`, `city_names: {}`, and the city's name in `everywhere` and as the key in `contacts`. With several: list them in `cities`, with their spellings in `city_names`.

Only Kazakh (`kk`) and Russian (`ru`) are supported. For one language, leave only that one in `languages`.

### 2. Telegram

1. In @BotFather: `/newbot`, a name, then a username ending in `bot`. The token appears there; it is needed in step 4 and can be found again through `/mybots` → the bot → API Token.
2. Two private channels: one for materials, one for finished videos.
3. The bot is an administrator in both, with the right to post.
4. One post in each channel after the bot was added. Without it the bot cannot learn the channel's id.

### 3. GitHub

1. Check `git --version` and `gh auth status`. If something is missing, offer to install it. If the user has no account, they make one at https://github.com/signup.
2. Sign in: the user runs `gh auth login --web -s workflow` and confirms in the browser. The `workflow` scope is needed to push `.github/workflows`.
3. If this folder is not a git repository yet: `git init -b main`, commit everything. If git has no name or email, set them for this repository only.
4. `gh repo create reels-helper --private --source . --push`. If the folder already has a remote that belongs to someone else, do not push there: create the user's own repository. First remove that remote with `git remote remove origin`. Do not fork: a fork of a public repository is public too.

### 4. Five keys

Each key goes to `https://github.com/OWNER/REPO/settings/secrets/actions/new`: **Name**, then **Secret**, then **Add secret**. Give the user that link with the real owner and repository. After each key check the name with `gh secret list`.

| Name | Where to get it |
|---|---|
| `TELEGRAM_BOT_TOKEN` | @BotFather, `/mybots` → the bot → API Token |
| `TELEGRAM_API_ID` | https://my.telegram.org → API development tools. Digits only. The sign-in code arrives in the Telegram app, not by SMS |
| `TELEGRAM_API_HASH` | The same page. Long, digits and letters |
| `ANTHROPIC_API_KEY` | https://platform.claude.com/settings/keys. Needs a balance under Billing; a Claude subscription does not cover it |
| `ELEVENLABS_API_KEY` | https://elevenlabs.io/app/settings/api-keys. Needs the Starter plan: the free plan does not give the bot these voices. Permissions: Text to Speech, Speech to Text, User |

"Failed to add secret" usually means that the name is already saved: the user opens it in the list and updates it. People often swap `api_id` and `api_hash`.

### 5. Channel ids

1. `gh workflow run reels.yml -f command=check`, then wait with `gh run watch` and read `gh run view --log`.
2. The line "Channels the bot has seen" gives the ids, starting with `-100`. If a channel is missing, the bot is not an administrator there or there is no new post.
3. The ids are not keys, so save them yourself: `gh secret set SOURCE_CHANNEL --body "-100..."` for materials and `gh secret set OUTPUT_CHANNEL --body "-100..."` for finished videos. Do not mix them up.

### 6. Check and first video

1. Run `check` again and read the log. The run is green even when a line says FAILED, so every line must say OK: the bot, both channels, Claude, ElevenLabs and both voices.
2. The user posts 5 to 10 clear photos or videos to the materials channel.
3. Say that the first video spends Claude balance and ElevenLabs credits, get a yes, then run `gh workflow run reels.yml -f command=make`. One video usually takes about 10 minutes.
4. If the run fails, read the log and explain the cause in plain words.
5. Tell the user that from now on the bot makes two videos every day by itself and spends money for them. To pause it: `gh workflow disable reels.yml`; to resume: `gh workflow enable reels.yml`. The schedule is in `.github/workflows/reels.yml`, in UTC.

## Everyday use, to explain at the end

- A city name in the caption makes the video for that city. No caption means a general video.
- A video in which a person speaks to viewers keeps that voice. The bot detects it.
- Several clips sent together as one post become one video when a person speaks in them.
- A video file with the caption «референс» sets the style of the next video. A link does not work.
- Captions go in when posting; the bot does not notice later edits. Files up to 500 MB.
- Check prices, terms, phone numbers and the language in every video before publishing it.

## Skills in this folder

`.claude/skills/` holds ready-made skills. Claude Code finds them by itself when this folder is open; nothing has to be installed. The daily bot does not use them: they are for editing by hand, when the user asks for something in the chat.

- `ffmpeg-skill`: cuts, joins, resizes, captions and exports a video or audio file on this computer. By kajisho5, MIT licence. It needs Python 3.10 or newer and ffmpeg; if ffmpeg is missing, offer to install it (`brew install ffmpeg` on a Mac, `winget install ffmpeg` on Windows).
- `9-effects-reels`: nine effects (dust, LiDAR scan, clones, endless frame, blueprint, freeze, circle card, slices, shock wave) for a vertical video in which a person speaks. By Meiram (github.com/Berekishev). It needs Python 3.10 to 3.14, ffmpeg and the packages in its `requirements.txt`; install them into a virtual environment. The first run downloads a model of about 170 MB: say so before you start.
- `reels-montazh`: titles and captions in paired fonts, kinetic text, diagrams on a white board, ten ready 3D icons and the same nine effects, laid over an already cut vertical video from a `plan.json`. By Meiram (github.com/Berekishev). It needs Python 3.10 or newer, ffmpeg and the packages named in its SKILL.md, in a virtual environment; on Linux also `libegl1 libgl1`. The first run downloads fonts and a model of about 15 MB. Use it for a whole edit; use `9-effects-reels` when only an effect is wanted.
- `vizavi-motion`: direction and quality rules for motion videos and product animation made from scratch. By Meiram (github.com/Berekishev). Instructions only, no scripts.

Keep each skill's LICENSE file and author with it.

## Changing the code

Tests: `pip install -r requirements.txt pytest`, `python -m playwright install chromium-headless-shell`, then `python -m pytest`. They need ffmpeg and use the made-up shop in `tests/config.yaml`.
