# 04 · Showfinder (TVmaze)

Search for any TV show and see its details in a web page: poster, cast, ratings,
every episode and more. Data comes from [TVmaze](https://www.tvmaze.com/api) (free, no key needed).

For a plain explanation of how the app, the TVmaze API, the automation and Power Automate fit together,
see [HOW_IT_WORKS.md](HOW_IT_WORKS.md).

```powershell
python 04-tvmaze\scripts\tvmaze_app.py
```

Your browser opens at `http://127.0.0.1:8000`. Leave the terminal running while you use the app, and press **Ctrl+C** in the terminal to stop it.
Options: `--port 8001` if 8000 is taken (it also tries the next few ports itself), `--no-browser`.

TVmaze only lists **TV shows**, so films won't be found.

## What it does

| Feature | Notes |
|---|---|
| Search as you type | Suggestions with posters after a short pause in typing. Use the arrow keys and Enter, or click. Press `/` anywhere to jump to the search box. |
| "Not the one you meant?" | Enter opens the best match straight away and lists the other matches above it (e.g. *The Odyssey* 1997 or 1992). |
| Show page | Backdrop image, poster (tilts with the mouse), status, network, schedule, genres, an animated rating ring, and links to TVmaze, IMDb and the official site. |
| Poster colours | The page's highlight colour is taken from each show's poster. |
| Next episode | A live countdown for shows still airing, shown in your local time. |
| At a glance | Seasons, episodes, total watch time, average episode rating, best season and top episode. |
| Binge planner | A slider for episodes a day, showing the date you'd finish. |
| Cast | Hover over an actor to see their character. Voice actors show their first few parts plus a count of the rest. The key crew is listed underneath. |
| Episode ratings heatmap | Every episode, coloured by its rating, with highest and lowest marked. Click a cell for details. |
| Episodes | Season tabs, with episode cards. Click a card for a pop-up, then use the arrow keys for previous and next. |
| Gallery | Posters and backgrounds, opened full size with arrow-key navigation. |
| Remembers | Recently viewed shows on the home page. The address (`?show=82`) can be bookmarked, and Back works. |
| Favourites | **☆ Add to favourites** on any show page adds it to your TV briefing's watchlist (in `automation/config.json`). Favourites are listed on the home page, with × to remove. |
| TV briefing | **Send me my briefing** on the home page runs the course automation, which emails your briefing through Power Automate. It then shows what was sent. One send a minute at most. |

Light and dark mode follow your computer's setting. Animations are switched off if you've
asked Windows for reduced motion.

## How it's built

The app keeps data, logic and output separate:

| File | Job |
|---|---|
| `scripts/tvmaze_client.py` | **Data and logic.** Calls TVmaze, caches replies for an hour, and turns the raw replies into tidy data. It works out stats such as watch time, the best and worst episodes and season averages. |
| `automation/tvmaze_automation.py` + `config.json` | **Course automation (Modules 6–8).** A batch script, separate from the app, that finds shows by genre or title at or above a minimum rating and writes them to `automation/output/`. All business settings are in `config.json`. Run it with `python 04-tvmaze/automation/tvmaze_automation.py`, or add `--config config.scifi.json` to use a different settings file. Each run is recorded in `automation/automation.log` (successes, warnings and errors, with timestamps). With `"send_to_flow": true` it also posts the results to a Power Automate flow (HTTP trigger), which emails them. The flow URL is a secret, so it lives in `automation/.env` (git-ignored; copy `.env.example`), never in the config. Use `--no-flow` to skip sending for one run. The optional `briefing` block in `config.json` turns the email into a personal TV briefing: when your watchlist shows are next on, the best-rated UK TV this week and hidden gems. Upcoming episodes get "Add to Outlook" buttons, so readers choose what goes in their calendar (nothing is added automatically). See `automation/power_automate.md`. |
| `scripts/tvmaze_config.py` | **Settings.** All the constants used by the server and the TVmaze client: API address, timeouts, cache length, display limits, port and security headers. Change a value here rather than in the code. |
| `scripts/tvmaze_lookup.py` | **Standalone exercise.** A short command-line script, separate from the app, that looks up one show using `requests.get()` and shows each step of the API call. It prints the request URL, the status code and timing, and every value next to the JSON path it came from. Run it with `python 04-tvmaze/scripts/tvmaze_lookup.py "the odyssey"`, and add `--raw` to see the JSON exactly as TVmaze sent it. |
| `scripts/tvmaze_app.py` | **Server.** A small web server (Python standard library only) that serves the page and answers `/api/search?q=` and `/api/show?id=`. It also runs the briefing (`POST /api/briefing`) and edits favourites (`GET`/`POST /api/watchlist`). Both of those only accept requests from the Showfinder page itself. |
| `web/index.html`, `styles.css`, `app.js` | **Output.** The page itself: plain HTML, CSS and JavaScript, with no frameworks and no build step. |

There's nothing to install; it only uses the Python standard library.

**Why a Python server and not just a web page?** It keeps the Python doing the real work. It
fetches a whole show (details, cast, crew, episodes and images) in **one** TVmaze call and
trims it down. It also caches replies, which keeps within TVmaze's limit of about 20 calls
per 10 seconds.

**Safety:**
- The server only listens on this computer (127.0.0.1).
- Text from TVmaze is always shown as plain text, never as HTML.
- Images are only loaded from TVmaze's image server.
- The server sends a Content Security Policy, so the page can only run its own script.

TVmaze's data is licensed CC BY-SA, and the page footer credits it.
