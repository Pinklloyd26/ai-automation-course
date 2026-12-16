"use strict";
/* Showfinder: the page's behaviour.

   The page asks our own Python server (tvmaze_app.py) for data:
     /api/search?q=...   -> shows matching some text
     /api/show?id=...    -> everything about one show
   and draws it. All text from TVmaze is inserted as plain text (never as HTML),
   so nothing in a show's summary can run as code on this page. */

// ---------- Settings ------------------------------------------------------------------
const EXAMPLES = ["The Odyssey", "Game of Thrones", "Breaking Bad", "The Office", "Doctor Who",
                  "Line of Duty", "Bluey", "Severance"];
const RECENT_KEY = "showfinder.recent";
const MAX_RECENT = 8;
const MAX_SUGGESTIONS = 8;
const MAX_ALTERNATIVES = 6;
const CAST_PREVIEW = 12;
const SEARCH_DELAY_MS = 220;      // wait for a pause in typing before searching
const IMAGE_HOST = "https://static.tvmaze.com/";

// Sequential blue ramp (light -> dark) for the ratings heatmap. Higher rating = stronger
// colour. Dark mode runs the same steps the other way, so high ratings stand out from the
// dark page instead of sinking into it.
const RAMP_LIGHT = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"];
const RAMP_DARK = ["#0e3d7e", "#1757ac", "#2370cd", "#338ced", "#6aabf1", "#9dc8f7", "#cce3fd"];

const darkMode = window.matchMedia("(prefers-color-scheme: dark)");
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

// Everything the page currently knows.
const state = {
  show: null,            // the show being viewed
  alternatives: [],      // other search matches, offered as "Did you mean"
  episodes: [],          // the show's episodes in order, for previous/next
  suggestions: [],       // the search dropdown's current list
  activeSuggestion: -1,  // which dropdown item the arrow keys are on
  searchTimer: null,
  searchAbort: null,
  loadToken: 0,          // stops a slow, older request overwriting a newer one
  countdownTimer: null,
  season: null,          // the season shown in the episode list
  galleryIndex: 0,
  favourites: undefined, // the briefing watchlist: undefined while loading, null if unreadable
  redrawFavourite: null, // updates the ☆/★ button on the show being viewed
};

const $ = (id) => document.getElementById(id);
const searchInput = $("search");
const suggestionList = $("suggestions");
const main = $("main");

// ======================================================================================
// Building page elements safely
// ======================================================================================

/** Make an element. Text children are added as text, never parsed as HTML. */
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value == null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (key === "style") Object.assign(node.style, value);
    else if (key.startsWith("on")) node.addEventListener(key.slice(2).toLowerCase(), value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat()) {
    if (child == null || child === false) continue;
    node.append(child instanceof Node ? child : String(child));
  }
  return node;
}

/** Make an SVG element (SVG needs its own namespace). */
function svg(tag, attrs = {}, ...children) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  node.append(...children);
  return node;
}

/** Only use images from TVmaze's image server. */
function safeImage(url) {
  return typeof url === "string" && url.startsWith(IMAGE_HOST) ? url : null;
}

/** A poster image, or a coloured box with the show's initials if there isn't one. */
function posterImage(url, name, className = "") {
  const src = safeImage(url);
  if (src) return el("img", { src, alt: "", loading: "lazy", class: className });
  const initials = name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("");
  return el("div", { class: `poster-fallback ${className}`, "aria-hidden": "true" }, initials);
}

/** An episode still, or a plain box if there isn't one. */
function stillImage(url) {
  const src = safeImage(url);
  return src ? el("img", { src, alt: "", loading: "lazy" }) : el("div", { class: "still-fallback" });
}

/** A link that opens in a new tab and doesn't give the other site access to this one. */
function externalLink(href, label, className = "button") {
  return el("a", { href, class: className, target: "_blank", rel: "noopener noreferrer" }, label);
}

// ======================================================================================
// Formatting
// ======================================================================================

const dateFormat = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric" });
const longDateFormat = new Intl.DateTimeFormat("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
const airFormat = new Intl.DateTimeFormat("en-GB", { weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });

/** '2013-06-02' -> '2 Jun 2013'. Read as a local date so it never shifts a day. */
function formatDate(isoDate) {
  return isoDate ? dateFormat.format(new Date(`${isoDate}T00:00:00`)) : "";
}

/** 'S2 · E9', allowing for episodes without a number. */
function episodeCode(episode) {
  return `S${episode.season} · E${episode.number ?? "?"}`;
}

function plural(count, word) {
  return `${count.toLocaleString("en-GB")} ${word}${count === 1 ? "" : "s"}`;
}

// ======================================================================================
// Talking to our server
// ======================================================================================

/** Ask our Python server for data. Throws an Error with a readable message on failure. */
async function api(path, signal) {
  let response;
  try {
    response = await fetch(path, { signal });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new Error("Can't reach the Showfinder server. Is tvmaze_app.py still running?");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || "Something went wrong. Try again.");
  return data;
}

/**
 * Ask our server to change something (send the briefing, edit favourites).
 * The X-Showfinder-Action header proves to the server that this page sent it: see from_our_page()
 * in tvmaze_app.py.
 */
async function apiPost(path, action, body = {}) {
  let response;
  try {
    response = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Showfinder-Action": action },
      body: JSON.stringify(body),
    });
  } catch {
    throw new Error("Can't reach the Showfinder server. Is tvmaze_app.py still running?");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || "Something went wrong. Try again.");
  return data;
}

// ======================================================================================
// Search box and suggestions
// ======================================================================================

searchInput.addEventListener("input", () => {
  clearTimeout(state.searchTimer);
  const query = searchInput.value.trim();
  if (query.length < 2) return hideSuggestions();
  state.searchTimer = setTimeout(() => suggest(query), SEARCH_DELAY_MS);
});

searchInput.addEventListener("keydown", (event) => {
  const open = !suggestionList.hidden && state.suggestions.length > 0;
  if (event.key === "ArrowDown" && open) {
    event.preventDefault();
    highlightSuggestion((state.activeSuggestion + 1) % state.suggestions.length);
  } else if (event.key === "ArrowUp" && open) {
    event.preventDefault();
    highlightSuggestion((state.activeSuggestion - 1 + state.suggestions.length) % state.suggestions.length);
  } else if (event.key === "Escape") {
    hideSuggestions();
  }
});

$("search-form").addEventListener("submit", (event) => {
  event.preventDefault();
  if (state.activeSuggestion >= 0 && !suggestionList.hidden) {
    openShow(state.suggestions[state.activeSuggestion].id, state.suggestions);
  } else {
    searchAndOpen(searchInput.value);
  }
});

searchInput.addEventListener("blur", () => setTimeout(hideSuggestions, 120));

/** Fetch matches for the dropdown while the user types. */
async function suggest(query) {
  state.searchAbort?.abort();
  state.searchAbort = new AbortController();
  try {
    const { results } = await api(`/api/search?q=${encodeURIComponent(query)}`, state.searchAbort.signal);
    if (searchInput.value.trim() !== query) return; // they've typed more since
    state.suggestions = results.slice(0, MAX_SUGGESTIONS);
    renderSuggestions(query);
  } catch (error) {
    if (error.name !== "AbortError") renderSuggestions(query, error.message);
  }
}

/** Draw the dropdown list of matching shows. */
function renderSuggestions(query, errorMessage) {
  state.activeSuggestion = -1;
  searchInput.removeAttribute("aria-activedescendant");
  if (errorMessage || state.suggestions.length === 0) {
    suggestionList.replaceChildren(el("li", { class: "empty" },
      errorMessage || `No TV shows match “${query}”. Check the spelling, or try fewer words.`));
  } else {
    suggestionList.replaceChildren(...state.suggestions.map((show, index) =>
      el("li", {
        class: "suggestion", role: "option", id: `suggestion-${index}`, "aria-selected": "false",
        onMousedown: (event) => event.preventDefault(), // keep focus in the box
        onClick: () => openShow(show.id, state.suggestions),
      },
      posterImage(show.poster, show.name),
      el("div", {},
        el("div", { class: "suggestion-name" }, show.name),
        el("div", { class: "suggestion-meta" }, [show.years, show.channel, show.genres.slice(0, 2).join(", ")]
          .filter(Boolean).join(" · "))),
      show.rating ? el("div", { class: "suggestion-rating" }, `★ ${show.rating}`) : null)));
  }
  suggestionList.hidden = false;
  searchInput.setAttribute("aria-expanded", "true");
}

function highlightSuggestion(index) {
  state.activeSuggestion = index;
  [...suggestionList.children].forEach((item, i) => item.setAttribute("aria-selected", String(i === index)));
  searchInput.setAttribute("aria-activedescendant", `suggestion-${index}`);
  suggestionList.children[index]?.scrollIntoView({ block: "nearest" });
}

function hideSuggestions() {
  suggestionList.hidden = true;
  state.activeSuggestion = -1;
  searchInput.setAttribute("aria-expanded", "false");
  searchInput.removeAttribute("aria-activedescendant");
}

/** Enter pressed: open the best match straight away, offering the others as alternatives. */
async function searchAndOpen(text) {
  const query = text.trim();
  if (!query) return searchInput.focus();
  hideSuggestions();
  searchInput.blur();
  enterShowLayout();
  renderSkeleton();
  const token = ++state.loadToken;
  try {
    const { results } = await api(`/api/search?q=${encodeURIComponent(query)}`);
    if (token !== state.loadToken) return;
    if (results.length === 0) {
      return renderMessage(`No TV shows found for “${query}”`,
        "Check the spelling or try fewer words. Showfinder covers TV shows only; films aren't on TVmaze.");
    }
    openShow(results[0].id, results);
  } catch (error) {
    if (token === state.loadToken) renderMessage("Search didn't work", error.message);
  }
}

// ======================================================================================
// Moving between pages (the address bar keeps ?show=ID, so Back and links work)
// ======================================================================================

function openShow(id, matches = []) {
  hideSuggestions();
  searchInput.value = "";
  searchInput.blur();
  const alternatives = matches.filter((m) => m.id !== id).slice(0, MAX_ALTERNATIVES);
  history.pushState({ id, alternatives }, "", `?show=${id}`);
  loadShow(id, alternatives);
}

function route(alternatives = []) {
  const id = new URLSearchParams(location.search).get("show");
  if (id) loadShow(id, alternatives);
  else goHome();
}

window.addEventListener("popstate", (event) => route(event.state?.alternatives || []));

$("brand").addEventListener("click", (event) => {
  event.preventDefault();
  history.pushState({}, "", location.pathname);
  goHome();
});

function goHome() {
  state.loadToken++;
  state.show = null;
  stopCountdown();
  document.body.classList.add("is-home");
  document.title = "Showfinder";
  searchInput.placeholder = "Search for a TV show…";
  main.replaceChildren();
  $("backdrop").classList.remove("is-visible");
  resetAccent();
  renderRecent();
}

function enterShowLayout() {
  document.body.classList.remove("is-home");
  searchInput.placeholder = "Search another show…";
}

/** Fetch one show and draw it. */
async function loadShow(id, alternatives = []) {
  enterShowLayout();
  stopCountdown();
  renderSkeleton();
  window.scrollTo({ top: 0 });
  const token = ++state.loadToken;
  try {
    const show = await api(`/api/show?id=${encodeURIComponent(id)}`);
    if (token !== state.loadToken) return;
    state.alternatives = alternatives;
    renderShow(show);
    rememberShow(show);
  } catch (error) {
    if (token !== state.loadToken) return;
    renderMessage("Couldn't load that show", error.message,
      el("button", { class: "button primary", onClick: () => loadShow(id, alternatives) }, "Try again"));
  }
}

// ======================================================================================
// Home page: examples and recently viewed
// ======================================================================================

function renderExamples() {
  $("examples").replaceChildren(...EXAMPLES.map((name) =>
    el("button", { class: "chip", type: "button", onClick: () => searchAndOpen(name) }, name)));
}

function readRecent() {
  try { return JSON.parse(localStorage.getItem(RECENT_KEY)) || []; } catch { return []; }
}

function rememberShow(show) {
  const entry = { id: show.id, name: show.name, poster: show.posterSmall, years: show.years };
  const recent = [entry, ...readRecent().filter((item) => item.id !== show.id)].slice(0, MAX_RECENT);
  try { localStorage.setItem(RECENT_KEY, JSON.stringify(recent)); } catch { /* storage full or blocked */ }
}

function renderRecent() {
  const recent = readRecent();
  $("recent").hidden = recent.length === 0;
  $("recent-row").replaceChildren(...recent.map((show) =>
    el("button", { class: "recent-item", type: "button", title: `${show.name} (${show.years})`,
                   onClick: () => openShow(show.id) },
      posterImage(show.poster, show.name), el("span", {}, show.name))));
}

// ======================================================================================
// Favourites and the TV briefing
// ======================================================================================

// The favourites are the briefing's watchlist in automation/config.json. Entries added here
// have an ID; ones typed into config.json by hand may only have a name, so match on either.

async function loadFavourites() {
  try {
    state.favourites = (await api("/api/watchlist")).favourites;
  } catch {
    state.favourites = null;   // the panel says so; the rest of the page still works
  }
  renderFavourites();
}

function findFavourite(show) {
  return (state.favourites || []).find((fav) =>
    fav.id != null ? fav.id === show.id : fav.name.toLowerCase() === show.name.toLowerCase());
}

/** Add or remove a show. Returns the new list, or throws with a readable message. */
async function changeFavourite(action, show) {
  const data = await apiPost("/api/watchlist", "watchlist", { action, id: show.id, name: show.name });
  state.favourites = data.favourites;
  renderFavourites();
}

function renderFavourites() {
  state.redrawFavourite?.();
  const box = $("favourites");
  if (state.favourites === null) {
    box.replaceChildren(el("span", { class: "briefing-note" }, "Couldn't read your favourites from automation/config.json."));
    return;
  }
  if (state.favourites.length === 0) {
    box.replaceChildren(el("span", { class: "briefing-note" }, "No favourites yet. Open a show and press ☆ Add to favourites."));
    return;
  }
  box.replaceChildren(...state.favourites.map((fav) => {
    // Shows saved with an ID open directly; name-only ones are searched for, like the examples.
    const open = () => (fav.id != null ? openShow(fav.id) : searchAndOpen(fav.name));
    return el("span", { class: "chip favourite" },
      el("button", { type: "button", class: "favourite-open", onClick: open }, `★ ${fav.name}`),
      fav.id != null && el("button", {
        type: "button", class: "favourite-remove", title: `Remove ${fav.name} from favourites`,
        "aria-label": `Remove ${fav.name} from favourites`,
        onClick: async (event) => {
          event.currentTarget.disabled = true;
          try { await changeFavourite("remove", fav); } catch (error) { showBriefingResult("error", error.message); }
        },
      }, "×"));
  }));
}

/** The ☆ / ★ button on a show page. */
function favouriteButton(show) {
  const button = el("button", { type: "button", class: "button favourite-toggle" });
  const draw = () => {
    if (!Array.isArray(state.favourites)) {   // still loading, or config.json couldn't be read
      button.disabled = true;
      button.textContent = state.favourites === null ? "Favourites unavailable" : "☆ Favourites…";
      return;
    }
    button.disabled = false;
    const isFavourite = Boolean(findFavourite(show));
    button.textContent = isFavourite ? "★ Remove from favourites" : "☆ Add to favourites";
    button.classList.toggle("is-favourite", isFavourite);
    button.setAttribute("aria-pressed", String(isFavourite));
    button.title = isFavourite ? "Stop including this show in your TV briefing" : "Include this show in your TV briefing";
  };
  button.addEventListener("click", async () => {
    const existing = findFavourite(show);
    button.disabled = true;
    try {
      // A name-only favourite is removed by name (the server matches it either way).
      await changeFavourite(existing ? "remove" : "add", show);
    } catch (error) {
      button.textContent = error.message;
      await new Promise((resolve) => setTimeout(resolve, 2500));
    }
    draw();
  });
  state.redrawFavourite = draw;   // so a change made elsewhere (or the first load) updates it
  draw();
  return button;
}

function showBriefingResult(kind, ...content) {
  const box = $("briefing-result");
  box.className = `briefing-result is-${kind}`;
  box.hidden = false;
  box.replaceChildren(...content);
}

/** "Send me my briefing": runs the automation on the server, which emails it via Power Automate. */
async function sendBriefing() {
  const button = $("briefing-button");
  button.disabled = true;
  button.textContent = "Sending…";
  showBriefingResult("busy", el("span", { class: "spinner", "aria-hidden": "true" }),
    "Building your briefing. This takes about 20 seconds.");
  try {
    const summary = await apiPost("/api/briefing", "briefing");
    const upcoming = summary.upcoming || [];
    const headline = summary.sent ? "Sent! Check your inbox." : "Built, but not emailed (send_to_flow is off in config.json).";
    showBriefingResult("done",
      el("strong", {}, headline),
      summary.subject && el("p", { class: "briefing-subject" }, summary.subject),
      upcoming.length
        ? el("ul", { class: "briefing-list" }, ...upcoming.map((item) =>
            el("li", {}, el("b", {}, item.show), ` · ${item.episode} · ${item.when}${item.channel ? ` · ${item.channel}` : ""}`)))
        : el("p", {}, "None of your favourites are on in the next few days."),
      el("p", { class: "briefing-note" },
        `${plural(summary.tv_picks || 0, "TV guide pick")} · ${plural(summary.hidden_gems || 0, "hidden gem")} · ` +
        `${summary.matched || 0} of ${plural(summary.checked || 0, "show")} matched your search`));
  } catch (error) {
    showBriefingResult("error", el("strong", {}, "The briefing wasn't sent. "), error.message);
  } finally {
    button.disabled = false;
    button.textContent = "Send me my briefing";
  }
}

$("briefing-button").addEventListener("click", sendBriefing);

// ======================================================================================
// Loading and message states
// ======================================================================================

function renderSkeleton() {
  main.replaceChildren(el("div", { class: "skeleton-hero", "aria-label": "Loading" },
    el("div", { class: "skeleton", style: { aspectRatio: "2 / 3" } }),
    el("div", { class: "skeleton-lines" },
      ...[["40%", 18], ["75%", 56], ["55%", 18], ["90%", 14], ["85%", 14], ["60%", 14]].map(([width, height]) =>
        el("div", { class: "skeleton", style: { width, height: `${height}px` } })))));
}

function renderMessage(title, text, ...actions) {
  main.replaceChildren(el("div", { class: "message" },
    el("h2", {}, title), el("p", {}, text), ...actions));
}

// ======================================================================================
// The show page
// ======================================================================================

function renderShow(show) {
  state.show = show;
  state.episodes = show.episodes;
  document.title = `${show.name} · Showfinder`;
  setBackdrop(show.backdrop || show.poster);
  themeFromPoster(show.posterSmall);

  main.replaceChildren(...[
    renderAlternatives(),
    renderHero(show),
    renderCountdown(show.nextEpisode),
    renderStats(show),
    renderCast(show),
    renderRatings(show),
    renderEpisodes(show),
    renderGallery(show),
  ].filter(Boolean));
  startCountdown(show.nextEpisode);
}

/** "Not the one? Also matching: ..." for searches with more than one result. */
function renderAlternatives() {
  if (state.alternatives.length === 0) return null;
  return el("div", { class: "alternatives" },
    el("span", {}, "Not the one you meant?"),
    ...state.alternatives.map((show) =>
      el("button", { class: "alt", type: "button", onClick: () => openShow(show.id, [currentShowCard(), ...state.alternatives]) },
        posterImage(show.poster, show.name), `${show.name}${show.years ? ` (${show.years})` : ""}`)));
}

/** The current show in the short form search results use. */
function currentShowCard() {
  const { id, name, years, posterSmall } = state.show;
  return { id, name, years, poster: posterSmall };
}

function renderHero(show) {
  const poster = posterImage(show.poster, show.name, "poster");
  const posterWrap = el("div", { class: "poster-wrap" }, poster);
  addTilt(posterWrap, poster);

  const channel = show.channelInfo
    ? (show.channelInfo.country ? `${show.channelInfo.name} (${show.channelInfo.country})` : show.channelInfo.name)
    : null;
  const facts = [show.years, channel, show.runtime && `${show.runtime} min episodes`, show.schedule, show.language]
    .filter(Boolean);

  const statusClass = show.status === "Running" ? "badge running" : "badge";
  return el("section", { class: "hero" },
    posterWrap,
    el("div", { class: "hero-info" },
      el("div", { class: "eyebrow" },
        show.status && el("span", { class: statusClass }, show.status),
        show.type && el("span", { class: "badge" }, show.type)),
      el("h1", {}, show.name),
      el("div", { class: "facts" }, ...facts.map((fact) => el("span", {}, fact))),
      show.genres.length ? el("div", { class: "genres" }, ...show.genres.map((g) => el("span", { class: "genre" }, g))) : null,
      el("div", { class: "hero-row" },
        show.rating ? ratingRing(show.rating) : el("div", { class: "rating-ring" },
          el("div", { class: "caption" }, el("b", {}, "Not rated yet"), "on TVmaze")),
        el("div", { class: "links" },
          favouriteButton(show),
          show.links.tvmaze && externalLink(show.links.tvmaze, "View on TVmaze", "button primary"),
          show.links.imdb && externalLink(show.links.imdb, "IMDb"),
          show.links.official && externalLink(show.links.official, "Official site"))),
      renderSummary(show.summary)));
}

/** An animated ring that fills to the rating out of 10. */
function ratingRing(rating) {
  const radius = 32;
  const circumference = 2 * Math.PI * radius;
  const value = svg("circle", { class: "value", cx: 38, cy: 38, r: radius,
                                "stroke-dasharray": circumference, "stroke-dashoffset": circumference });
  // Start empty, then fill on the next frame so the CSS transition animates it.
  requestAnimationFrame(() => requestAnimationFrame(() =>
    value.setAttribute("stroke-dashoffset", circumference * (1 - rating / 10))));
  return el("div", { class: "rating-ring", role: "img", "aria-label": `Rated ${rating} out of 10 on TVmaze` },
    el("div", { class: "ring" },
      svg("svg", { viewBox: "0 0 76 76" }, svg("circle", { class: "track", cx: 38, cy: 38, r: radius }), value),
      el("strong", {}, rating.toFixed(1))),
    el("div", { class: "caption" }, el("b", {}, "out of 10"), "TVmaze viewer rating"));
}

/** The show's summary, cut to four lines with a "Read more" button if it's long. */
function renderSummary(text) {
  if (!text) return el("p", { class: "summary" }, "TVmaze doesn't have a summary for this show yet.");
  const summary = el("div", { class: "summary" }, ...text.split("\n\n").map((para) => el("p", {}, para)));
  if (text.length < 420) return summary;
  summary.classList.add("is-clamped");
  const toggle = el("button", { class: "text-button", type: "button", "aria-expanded": "false",
    onClick: () => {
      const clamped = summary.classList.toggle("is-clamped");
      toggle.textContent = clamped ? "Read more" : "Show less";
      toggle.setAttribute("aria-expanded", String(!clamped));
    } }, "Read more");
  return el("div", {}, summary, toggle);
}

/** Tilt the poster slightly towards the mouse pointer. */
function addTilt(wrap, poster) {
  if (reducedMotion.matches) return;
  wrap.addEventListener("pointermove", (event) => {
    const box = wrap.getBoundingClientRect();
    const x = (event.clientX - box.left) / box.width - 0.5;
    const y = (event.clientY - box.top) / box.height - 0.5;
    poster.style.transform = `rotateY(${x * 14}deg) rotateX(${-y * 14}deg) scale(1.02)`;
  });
  wrap.addEventListener("pointerleave", () => { poster.style.transform = ""; });
}

function setBackdrop(url) {
  const backdrop = $("backdrop");
  backdrop.classList.remove("is-visible");
  const src = safeImage(url);
  if (!src) return;
  const image = new Image();
  image.onload = () => {
    if (state.show?.backdrop !== url && state.show?.poster !== url) return; // moved on
    backdrop.style.backgroundImage = `url("${src}")`;
    backdrop.classList.add("is-visible");
  };
  image.src = src;
}

// ---------- Accent colour from the poster ----------------------------------------------

/** Find the poster's strongest colour and use it to tint buttons, the ring and so on. */
function themeFromPoster(url) {
  resetAccent();
  const src = safeImage(url);
  if (!src) return;
  const showId = state.show.id;
  const image = new Image();
  image.crossOrigin = "anonymous"; // TVmaze allows this, so we can read the pixels
  image.onload = () => {
    if (state.show?.id !== showId) return;
    const hue = dominantHue(image);
    if (hue === null) return; // a black-and-white poster: keep the default blue
    const dark = darkMode.matches;
    document.documentElement.style.setProperty("--accent", `hsl(${hue} 75% ${dark ? 62 : 42}%)`);
    document.documentElement.style.setProperty("--accent-ink", dark ? "#0b0b0d" : "#ffffff");
  };
  image.src = src;
}

/** The most common vivid hue in an image (0-359), or null if it has hardly any colour. */
function dominantHue(image) {
  const size = 40;
  const canvas = el("canvas", { width: size, height: size });
  const context = canvas.getContext("2d", { willReadFrequently: true });
  context.drawImage(image, 0, 0, size, size);
  let pixels;
  try { pixels = context.getImageData(0, 0, size, size).data; } catch { return null; }

  const bins = new Array(36).fill(0); // 10-degree slices of the colour wheel
  const hueSums = new Array(36).fill(0);
  for (let i = 0; i < pixels.length; i += 4) {
    const [r, g, b] = [pixels[i] / 255, pixels[i + 1] / 255, pixels[i + 2] / 255];
    const max = Math.max(r, g, b), min = Math.min(r, g, b), chroma = max - min;
    const light = (max + min) / 2;
    if (chroma < 0.18 || light < 0.12 || light > 0.92) continue; // skip greys, blacks, whites
    let hue = max === r ? ((g - b) / chroma) % 6 : max === g ? (b - r) / chroma + 2 : (r - g) / chroma + 4;
    hue = (hue * 60 + 360) % 360;
    const bin = Math.floor(hue / 10);
    bins[bin] += chroma;
    hueSums[bin] += hue * chroma;
  }
  const best = bins.indexOf(Math.max(...bins));
  if (bins[best] < 3) return null;
  return Math.round(hueSums[best] / bins[best]);
}

function resetAccent() {
  document.documentElement.style.removeProperty("--accent");
  document.documentElement.style.removeProperty("--accent-ink");
}

// ---------- Next episode countdown -----------------------------------------------------

function renderCountdown(episode) {
  if (!episode?.airstamp || new Date(episode.airstamp) <= new Date()) return null;
  return el("section", { class: "card countdown", "aria-label": "Next episode" },
    el("div", {},
      el("div", { class: "label" }, "Next episode"),
      el("div", { class: "title" }, `${episodeCode(episode)} · ${episode.name}`),
      el("div", { class: "when" }, `${airFormat.format(new Date(episode.airstamp))}, your time`)),
    el("div", { class: "clock", id: "clock", "aria-live": "off" }));
}

function startCountdown(episode) {
  const clock = $("clock");
  if (!clock) return;
  const target = new Date(episode.airstamp).getTime();
  const tick = () => {
    const seconds = Math.max(0, Math.floor((target - Date.now()) / 1000));
    if (seconds === 0) {
      clock.replaceChildren(el("div", {}, el("b", {}, "Now"), el("span", {}, "airing")));
      return stopCountdown();
    }
    const parts = [["days", Math.floor(seconds / 86400)], ["hrs", Math.floor(seconds / 3600) % 24],
                   ["mins", Math.floor(seconds / 60) % 60], ["secs", seconds % 60]];
    clock.replaceChildren(...parts.map(([label, value]) =>
      el("div", {}, el("b", {}, String(value).padStart(2, "0")), el("span", {}, label))));
  };
  tick();
  state.countdownTimer = setInterval(tick, 1000);
}

function stopCountdown() {
  clearInterval(state.countdownTimer);
  state.countdownTimer = null;
}

// ---------- Stats and binge planner ----------------------------------------------------

function renderStats(show) {
  const stats = show.stats;
  if (stats.episodes === 0) return null;
  const hours = Math.round(stats.watchMinutes / 60);
  const best = state.episodes.find((e) => e.id === stats.bestEpisodeId);
  const bestSeason = show.seasons.find((s) => s.number === stats.bestSeason);

  const tiles = [
    tile("Seasons", stats.seasons),
    tile("Episodes", stats.airedEpisodes.toLocaleString("en-GB"),
         stats.upcomingEpisodes ? `+ ${stats.upcomingEpisodes} announced` : "aired so far"),
    tile("Time to watch it all", formatWatchTime(stats.watchMinutes),
         hours >= 48 ? `about ${Math.round(hours / 24)} days non-stop` : "of TV"),
    tile("Average episode", stats.averageRating ? `${stats.averageRating}/10` : "–",
         stats.ratedEpisodes ? `from ${plural(stats.ratedEpisodes, "rated episode")}` : "no episode ratings yet"),
  ];
  if (bestSeason) tiles.push(tile("Best season", `Season ${bestSeason.number}`, `averages ${bestSeason.averageRating}/10`));
  if (best) {
    tiles.push(el("div", { class: "card tile" },
      el("div", { class: "tile-label" }, `Top episode · ★ ${best.rating}`),
      el("button", { class: "tile-link", type: "button", onClick: () => openEpisode(best.id) }, best.name),
      el("div", { class: "tile-note" }, episodeCode(best))));
  }

  return el("section", { class: "block" },
    el("div", { class: "block-head" }, el("h2", {}, "At a glance")),
    el("div", { class: "tiles" }, ...tiles),
    stats.airedEpisodes > 3 ? bingePlanner(stats) : null);
}

/** '3h 20m' for short shows, '406 hrs' for long ones. */
function formatWatchTime(minutes) {
  if (minutes < 60) return `${minutes} min`;
  if (minutes < 600) return `${Math.floor(minutes / 60)}h ${minutes % 60}m`;
  return `${Math.round(minutes / 60).toLocaleString("en-GB")} hrs`;
}

function tile(label, value, note) {
  return el("div", { class: "card tile" },
    el("div", { class: "tile-label" }, label),
    el("div", { class: "tile-value" }, String(value)),
    note ? el("div", { class: "tile-note" }, note) : null);
}

/** "Watch N episodes a day and you'll finish on ..." with a slider. */
function bingePlanner(stats) {
  const minutesPerEpisode = stats.watchMinutes / stats.airedEpisodes;
  const slider = el("input", { type: "range", min: 1, max: Math.min(20, stats.airedEpisodes), value: 3, id: "binge-rate",
                               "aria-label": "Episodes per day" });
  const output = el("output", { for: "binge-rate" });
  const result = el("p", { class: "result" });
  const detail = el("p", {});

  const update = () => {
    const perDay = Number(slider.value);
    const days = Math.ceil(stats.airedEpisodes / perDay);
    const finish = new Date();
    finish.setDate(finish.getDate() + days - 1);
    const minutesPerDay = Math.round(perDay * minutesPerEpisode);
    output.textContent = perDay;
    result.textContent = days === 1 ? "You'd finish today." : `You'd finish on ${longDateFormat.format(finish)}.`;
    detail.textContent = `That's ${plural(days, "day")} at about ${minutesPerDay >= 90
      ? `${(minutesPerDay / 60).toFixed(1)} hours` : `${minutesPerDay} minutes`} a day.`;
  };
  slider.addEventListener("input", update);
  update();

  return el("div", { class: "card binge" },
    el("div", {}, el("h3", {}, "Binge planner"), result, detail),
    el("label", { class: "binge-control" }, "Episodes a day", slider, output));
}

// ---------- Cast and crew --------------------------------------------------------------

function renderCast(show) {
  if (show.cast.length === 0 && show.crew.length === 0) return null;
  const grid = el("div", { class: "cast" });
  const drawCast = (count) => grid.replaceChildren(...show.cast.slice(0, count).map(personCard));
  drawCast(CAST_PREVIEW);

  const more = show.cast.length > CAST_PREVIEW
    ? el("button", { class: "button", type: "button", style: { marginTop: "16px" },
                     onClick: (event) => { drawCast(show.cast.length); event.currentTarget.remove(); } },
         `Show all ${show.cast.length} cast`)
    : null;

  const anyCharacterPhotos = show.cast.some((person) => safeImage(person.characterPhoto));
  return el("section", { class: "block" },
    el("div", { class: "block-head" }, el("h2", {}, "Cast"),
      anyCharacterPhotos ? el("p", {}, "Hover over a photo to see the character") : null),
    show.cast.length ? grid : el("p", { class: "summary" }, "No cast listed on TVmaze."),
    more,
    show.crew.length ? el("div", { class: "crew" }, ...show.crew.map((group) =>
      el("div", {}, el("h3", {}, group.people.length > 1 ? `${group.role}s` : group.role),
        el("p", {}, group.people.join(", "))))) : null);
}

function personCard(person) {
  const characterPhoto = safeImage(person.characterPhoto);
  let role = person.characters.join(", ");
  if (person.moreCharacters) role += ` and ${plural(person.moreCharacters, "other")}`;
  const tag = person.voice ? "Voice" : person.self ? "As themselves" : null;
  const content = [
    el("div", { class: "person-photo" },
      posterImage(person.photo, person.name),
      characterPhoto ? el("img", { src: characterPhoto, alt: "", loading: "lazy", class: "as-character" }) : null,
      tag ? el("span", { class: "tag" }, tag) : null),
    el("div", { class: "person-name" }, person.name),
    el("div", { class: "person-role" }, role ? `as ${role}` : ""),
  ];
  return person.url
    ? el("a", { class: "person", href: person.url, target: "_blank", rel: "noopener noreferrer",
                title: `${person.name} on TVmaze` }, ...content)
    : el("div", { class: "person" }, ...content);
}

// ---------- Ratings heatmap ------------------------------------------------------------

/** Every episode as a coloured cell: seasons down the side, episode numbers along the top. */
function renderRatings(show) {
  const { stats } = show;
  if (state.episodes.length < 2) return null;

  const ramp = darkMode.matches ? RAMP_DARK : RAMP_LIGHT;
  // Scale the colours to this show's own range, so differences within it are visible.
  // Widen very narrow ranges so near-identical ratings don't look wildly different.
  let low = stats.lowestRating ?? 0, high = stats.highestRating ?? 10;
  if (high - low < 1) { const middle = (high + low) / 2; low = middle - 0.5; high = middle + 0.5; }
  const colourFor = (rating) => rampColour(ramp, (rating - low) / (high - low));

  const maxEpisode = Math.max(...state.episodes.map((e) => e.number || 0), 1);
  const grid = el("div", { class: "heatmap", role: "group", "aria-label": "Episode ratings by season",
                           style: { gridTemplateColumns: `auto auto repeat(${maxEpisode}, 38px)` } });

  grid.append(el("div", {}), el("div", { class: "col-label" }, "Avg"), ...Array.from({ length: maxEpisode }, (_, i) =>
    el("div", { class: "col-label", "aria-hidden": "true" }, i + 1)));

  for (const season of show.seasons) {
    const byNumber = new Map(state.episodes.filter((e) => e.season === season.number).map((e) => [e.number, e]));
    grid.append(el("div", { class: "row-label" }, `Season ${season.number}`),
                el("div", { class: "season-average" }, season.averageRating ? `★ ${season.averageRating}` : ""));
    for (let number = 1; number <= maxEpisode; number++) {
      const episode = byNumber.get(number);
      grid.append(episode ? heatCell(episode, stats, colourFor) : el("div", {}));
    }
  }

  const legend = el("div", { class: "heatmap-legend" },
    stats.ratedEpisodes ? el("div", { class: "legend-scale" },
      el("span", {}, low.toFixed(1)),
      el("div", { class: "legend-bar", style: { background: `linear-gradient(90deg, ${ramp.join(", ")})` } }),
      el("span", {}, high.toFixed(1))) : null,
    el("span", { class: "legend-swatch" }, el("i", { class: "no-rating" }), "No rating yet"),
    stats.upcomingEpisodes ? el("span", { class: "legend-swatch" }, el("i", { class: "upcoming" }), "Not aired yet") : null,
    stats.bestEpisodeId ? el("span", {}, "★ highest rated   ▼ lowest rated") : null);

  return el("section", { class: "block" },
    el("div", { class: "block-head" },
      el("h2", {}, "Episode ratings"),
      el("p", {}, stats.ratedEpisodes
        ? `Colours run from this show's lowest-rated episode to its highest. ${darkMode.matches ? "Brighter" : "Darker"} is better. Click any episode for details.`
        : "TVmaze doesn't have episode ratings for this show yet.")),
    el("div", { class: "card heatmap-card" }, grid, legend),
    renderHighlights(stats));
}

function heatCell(episode, stats, colourFor) {
  const isBest = episode.id === stats.bestEpisodeId;
  const isWorst = episode.id === stats.worstEpisodeId;
  const label = [`${episodeCode(episode)}: ${episode.name}`,
                 episode.rating ? `rated ${episode.rating}` : episode.aired ? "no rating yet" : "not aired yet",
                 isBest ? "highest rated episode" : null, isWorst ? "lowest rated episode" : null]
    .filter(Boolean).join(", ");
  const cell = el("button", {
    class: ["cell", episode.rating ? "" : episode.aired ? "no-rating" : "upcoming", isBest ? "best" : "", isWorst ? "worst" : ""].join(" "),
    type: "button", "aria-label": label, onClick: () => openEpisode(episode.id),
  }, episode.rating ? episode.rating.toFixed(1) : "–");
  if (episode.rating) {
    const background = colourFor(episode.rating);
    cell.style.background = background;
    cell.style.color = isLight(background) ? "#0b0b0d" : "#ffffff";
  }
  if (isBest || isWorst) cell.append(el("span", { class: "marker", "aria-hidden": "true" }, isBest ? "★" : "▼"));
  addTooltip(cell, () => [
    el("b", {}, episode.name),
    `${episodeCode(episode)}${episode.airdate ? ` · ${formatDate(episode.airdate)}` : ""}`,
    el("br"),
    episode.rating ? `★ ${episode.rating} / 10` : episode.aired ? "No rating yet" : "Not aired yet",
  ]);
  return cell;
}

/** Best and worst episodes as clickable cards under the heatmap. */
function renderHighlights(stats) {
  const best = state.episodes.find((e) => e.id === stats.bestEpisodeId);
  const worst = state.episodes.find((e) => e.id === stats.worstEpisodeId);
  if (!best || !worst) return null;
  const card = (episode, kicker) => el("button", { class: "card highlight", type: "button", onClick: () => openEpisode(episode.id) },
    stillImage(episode.image),
    el("div", {}, el("div", { class: "kicker" }, `${kicker} · ★ ${episode.rating}`),
      el("div", { class: "name" }, episode.name), el("div", { class: "tile-note" }, episodeCode(episode))));
  return el("div", { class: "highlights" }, card(best, "Highest rated"), card(worst, "Lowest rated"));
}

/** Pick a colour part-way along the ramp (0 = first step, 1 = last). */
function rampColour(ramp, position) {
  const scaled = Math.min(1, Math.max(0, position)) * (ramp.length - 1);
  const index = Math.min(Math.floor(scaled), ramp.length - 2);
  const mix = scaled - index;
  const [a, b] = [hexToRgb(ramp[index]), hexToRgb(ramp[index + 1])];
  const channels = a.map((value, i) => Math.round(value + (b[i] - value) * mix));
  return `rgb(${channels.join(", ")})`;
}

function hexToRgb(hex) {
  return [1, 3, 5].map((start) => parseInt(hex.slice(start, start + 2), 16));
}

/** Whether a colour is light enough to need dark text on it. */
function isLight(rgbText) {
  const [r, g, b] = rgbText.match(/\d+/g).map(Number).map((v) => {
    const c = v / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.25;
}

// ---------- Episode list ---------------------------------------------------------------

function renderEpisodes(show) {
  if (show.seasons.length === 0) return null;
  // Running shows open on their latest season; finished ones start at the beginning.
  const latestAired = [...show.seasons].reverse().find((s) =>
    state.episodes.some((e) => e.season === s.number && e.aired));
  state.season = show.status === "Running" && latestAired ? latestAired.number : show.seasons[0].number;

  const tabs = el("div", { class: "season-tabs", role: "tablist", "aria-label": "Seasons" });
  const panel = el("div", { role: "tabpanel" });

  const draw = () => {
    tabs.replaceChildren(...show.seasons.map((season) =>
      el("button", { class: "season-tab", role: "tab", type: "button", "aria-selected": String(season.number === state.season),
                     onClick: () => { state.season = season.number; draw(); } }, `Season ${season.number}`)));
    const season = show.seasons.find((s) => s.number === state.season);
    const episodes = state.episodes.filter((e) => e.season === state.season);
    const range = [formatDate(season.premiere), formatDate(season.end)].filter(Boolean).join(" – ");
    panel.replaceChildren(
      el("p", { class: "season-meta" }, [plural(season.episodeCount, "episode"), range,
        season.averageRating ? `average ★ ${season.averageRating}` : null].filter(Boolean).join(" · ")),
      el("div", { class: "episodes" }, ...episodes.map((episode, i) => episodeCard(episode, i))));
  };
  draw();
  requestAnimationFrame(() => {
    const selected = tabs.querySelector('[aria-selected="true"]');
    if (selected) tabs.scrollLeft = selected.offsetLeft - tabs.offsetLeft - 8;
  });

  return el("section", { class: "block", id: "episodes" },
    el("div", { class: "block-head" }, el("h2", {}, "Episodes")), tabs, panel);
}

function episodeCard(episode, index) {
  return el("button", { class: "card episode", type: "button", onClick: () => openEpisode(episode.id),
                        style: { animationDelay: `${Math.min(index, 12) * 30}ms` } },
    stillImage(episode.image),
    el("div", { class: "episode-body" },
      el("div", { class: "episode-top" },
        el("span", {}, `${episodeCode(episode)} · ${episode.aired ? formatDate(episode.airdate) : `Airs ${formatDate(episode.airdate) || "soon"}`}`),
        episode.rating ? el("span", { class: "score" }, `★ ${episode.rating.toFixed(1)}`) : null),
      el("div", { class: "episode-name" }, episode.name),
      episode.summary ? el("p", { class: "episode-summary" }, episode.summary) : null));
}

// ---------- Episode details pop-up -----------------------------------------------------

function openEpisode(id) {
  const index = state.episodes.findIndex((e) => e.id === id);
  if (index === -1) return;
  const episode = state.episodes[index];
  const dialog = $("episode-dialog");
  const previous = state.episodes[index - 1];
  const next = state.episodes[index + 1];

  dialog.replaceChildren(
    el("button", { class: "close", type: "button", "aria-label": "Close", onClick: () => dialog.close() }, "×"),
    stillImage(episode.image),
    el("div", { class: "dialog-body" },
      el("div", { class: "tile-label" }, `Season ${episode.season} · Episode ${episode.number ?? "special"}`),
      el("h2", {}, episode.name),
      el("div", { class: "meta" },
        episode.airdate ? el("span", {}, `${episode.aired ? "Aired" : "Airs"} ${formatDate(episode.airdate)}`) : null,
        episode.runtime ? el("span", {}, `${episode.runtime} min`) : null,
        el("span", {}, episode.rating ? `★ ${episode.rating} / 10` : "No rating yet")),
      ...(episode.summary ? episode.summary.split("\n\n").map((p) => el("p", {}, p))
                          : [el("p", { class: "summary" }, "No summary on TVmaze yet.")]),
      el("div", { class: "dialog-actions" },
        el("button", { class: "button", type: "button", disabled: !previous, onClick: () => previous && openEpisode(previous.id) }, "← Previous"),
        episode.url ? externalLink(episode.url, "View on TVmaze") : null,
        el("button", { class: "button", type: "button", disabled: !next, onClick: () => next && openEpisode(next.id) }, "Next →"))));
  dialog.onkeydown = (event) => {
    if (event.key === "ArrowLeft" && previous) openEpisode(previous.id);
    if (event.key === "ArrowRight" && next) openEpisode(next.id);
  };
  if (dialog.open) dialog.querySelector(".close").focus(); // keep arrow keys working
  else dialog.showModal();
}

// ---------- Image gallery and lightbox -------------------------------------------------

function renderGallery(show) {
  const pictures = show.gallery.filter((picture) => safeImage(picture.thumb) && safeImage(picture.full));
  if (pictures.length < 2) return null;
  return el("section", { class: "block" },
    el("div", { class: "block-head" }, el("h2", {}, "Gallery"), el("p", {}, plural(pictures.length, "image"))),
    el("div", { class: "gallery" }, ...pictures.map((picture, index) =>
      el("button", { type: "button", "aria-label": `Open ${picture.type} image ${index + 1}`,
                     onClick: () => openLightbox(pictures, index) },
        el("img", { src: picture.thumb, alt: "", loading: "lazy" })))));
}

function openLightbox(pictures, index) {
  const dialog = $("lightbox");
  state.galleryIndex = (index + pictures.length) % pictures.length;
  const picture = pictures[state.galleryIndex];
  dialog.replaceChildren(
    el("button", { class: "close", type: "button", "aria-label": "Close", onClick: () => dialog.close() }, "×"),
    el("img", { src: picture.full, alt: `${state.show.name} ${picture.type}` }),
    el("div", { class: "lightbox-bar" },
      el("button", { type: "button", onClick: () => openLightbox(pictures, state.galleryIndex - 1) }, "← Previous"),
      el("span", {}, `${state.galleryIndex + 1} of ${pictures.length} · ${picture.type}`),
      el("button", { type: "button", onClick: () => openLightbox(pictures, state.galleryIndex + 1) }, "Next →")));
  dialog.onkeydown = (event) => {
    if (event.key === "ArrowLeft") openLightbox(pictures, state.galleryIndex - 1);
    if (event.key === "ArrowRight") openLightbox(pictures, state.galleryIndex + 1);
  };
  if (dialog.open) dialog.querySelector(".close").focus();
  else dialog.showModal();
}

// Clicking the dark area around a pop-up closes it.
for (const dialog of document.querySelectorAll("dialog")) {
  dialog.addEventListener("click", (event) => { if (event.target === dialog) dialog.close(); });
}

// ---------- Tooltip --------------------------------------------------------------------

/** Show a small label next to an element on hover or keyboard focus. */
function addTooltip(target, makeContent) {
  const tooltip = $("tooltip");
  const show = () => {
    tooltip.replaceChildren(...makeContent());
    tooltip.hidden = false;
    const box = target.getBoundingClientRect();
    const left = Math.min(box.left + box.width / 2 - tooltip.offsetWidth / 2, innerWidth - tooltip.offsetWidth - 8);
    tooltip.style.left = `${Math.max(8, left)}px`;
    tooltip.style.top = `${box.top - tooltip.offsetHeight - 10 < 8 ? box.bottom + 10 : box.top - tooltip.offsetHeight - 10}px`;
  };
  const hide = () => { tooltip.hidden = true; };
  target.addEventListener("mouseenter", show);
  target.addEventListener("focus", show);
  target.addEventListener("mouseleave", hide);
  target.addEventListener("blur", hide);
  target.addEventListener("click", hide);
}
window.addEventListener("scroll", () => { $("tooltip").hidden = true; }, { passive: true });

// ======================================================================================
// Keyboard shortcut, theme changes, and start-up
// ======================================================================================

document.addEventListener("keydown", (event) => {
  const typing = ["INPUT", "TEXTAREA"].includes(document.activeElement?.tagName);
  if (event.key === "/" && !typing && !document.querySelector("dialog[open]")) {
    event.preventDefault();
    searchInput.focus();
  }
});

// If the computer switches between light and dark mode, redraw with the right colours.
darkMode.addEventListener("change", () => { if (state.show) renderShow(state.show); });

renderExamples();
loadFavourites();
route(history.state?.alternatives || []);
