"""Turn a 7-day forecast into a short summary in the style of a weather report.

No AI involved: a set of rules looks at the numbers, spots the patterns (wet spells,
temperature trend, frost, wind, the best day) and picks a sentence template to match.
Every threshold is a named setting below, so the wording is easy to tune.
"""
import textwrap
from datetime import date

# --- Settings: what counts as wet, frosty, windy... ------------------------------
WET_MM = 1.0             # a day with at least this much rain counts as wet...
WET_CHANCE = 60          # ...or this % chance of rain with at least a little forecast
HEAVY_MM = 5.0           # mention the amount if the wettest day reaches this
FROST_C = 0              # lows at or below this mean frost
WINDY_MPH = 25           # sustained wind at or above this counts as windy
VERY_WINDY_MPH = 40
LIGHT_WIND_MPH = 12      # every day below this: "winds stay light"
TREND_C = 3              # change in average highs (start vs end of week) worth mentioning
STEADY_RANGE_C = 4       # highs within this range all week count as "steady"

SNOW_CODES = {71, 73, 75, 77, 85, 86}
THUNDER_CODES = {95, 96, 99}
FOG_CODES = {45, 48}

# Average high (°C) -> the word for the week. First match wins.
TEMPERATURE_WORDS = [(3, "cold"), (8, "chilly"), (14, "mild"), (19, "pleasant"), (24, "warm"), (99, "hot")]


# --- Small helpers -----------------------------------------------------------------
def day_name(i, days):
    if i == 0:
        return "today"
    if i == 1:
        return "tomorrow"
    return days[i].strftime("%A")


def when(indices, days):
    """Describe a set of days naturally: 'on Thursday', 'tomorrow and Saturday',
    'from Thursday to Saturday'. Runs of 3+ days in a row are shortened to 'from X to Y'."""
    runs, run = [], [indices[0]]
    for i in indices[1:]:
        if i == run[-1] + 1:
            run.append(i)
        else:
            runs.append(run)
            run = [i]
    runs.append(run)

    phrases = []
    for r in runs:
        if len(r) >= 3:
            phrases.append(f"from {day_name(r[0], days)} to {day_name(r[-1], days)}")
        else:
            phrases.extend(day_name(i, days) for i in r)
    text = phrases[0] if len(phrases) == 1 else ", ".join(phrases[:-1]) + " and " + phrases[-1]
    starts_plain = text.startswith(("today", "tomorrow", "from"))
    return text if starts_plain else "on " + text


def capitalise(sentence):
    return sentence[0].upper() + sentence[1:]


def number(value):
    return f"{round(value) + 0:.0f}"  # + 0 turns -0 into 0


# --- The summary -------------------------------------------------------------------
def write_summary(place_name, daily, labels):
    """Build the summary. `daily` is Open-Meteo's daily forecast; `labels` turns a weather code into words."""
    days = [date.fromisoformat(d) for d in daily["time"]]
    n = len(days)
    highs = daily["temperature_2m_max"]
    lows = daily["temperature_2m_min"]
    rain_mm = [v or 0 for v in daily["precipitation_sum"]]
    rain_chance = [v or 0 for v in daily["precipitation_probability_max"]]
    wind = [v or 0 for v in daily["wind_speed_10m_max"]]
    codes = daily["weather_code"]

    wet = [i for i in range(n) if rain_mm[i] >= WET_MM or (rain_chance[i] >= WET_CHANCE and rain_mm[i] > 0)]
    dry = [i for i in range(n) if i not in wet]
    sentences = []

    # 1. Headline: the character of the week.
    average_high = sum(highs) / n
    temp_word = next(word for limit, word in TEMPERATURE_WORDS if average_high <= limit)
    if any(c in SNOW_CODES for c in codes):
        wet_word = "wintry"
    elif not wet:
        wet_word = "dry"
    elif len(wet) <= 2:
        wet_word = "mostly dry"
    elif len(wet) <= 4:
        wet_word = "changeable"
    else:
        wet_word = "wet"
    sentences.append(f"A {temp_word}, {wet_word} week ahead for {place_name}.")

    # 2. Today.
    today = labels.get(codes[0], "mixed weather").lower().replace("clear sky", "clear")
    if today.startswith("thunderstorm"):
        today = "a " + today  # "brings a thunderstorm", not "brings thunderstorm"
    verb = "looks" if codes[0] in (0, 1, 2, 3) else "brings"
    today_text = f"Today {verb} {today}, with a high of {number(highs[0])}°C"
    if rain_chance[0] >= 30 and 0 not in wet:
        today_text += f" and a {rain_chance[0]:.0f}% chance of a shower"
    sentences.append(today_text + ".")

    # 3. Rain (or snow): when, how much, and whether it clears.
    snowy_wet_days = [i for i in wet if codes[i] in SNOW_CODES]
    if wet and len(snowy_wet_days) == len(wet):
        precip = "snow"
    elif snowy_wet_days:
        precip = "rain or snow"
    else:
        precip = "rain"
    if not wet:
        sentences.append("It should stay dry all week, so a good one for getting outdoors.")
    elif len(wet) == n:
        heaviest = max(wet, key=lambda i: rain_mm[i])
        sentences.append(f"Expect {precip} every day, with the wettest {when([heaviest], days)} "
                         f"(around {number(rain_mm[heaviest])}mm).")
    else:
        if wet[0] >= 3:
            text = f"A dry start, but {precip} is likely {when(wet, days)}"
        else:
            text = f"{capitalise(precip)} is most likely {when(wet, days)}"
        heaviest = max(wet, key=lambda i: rain_mm[i])
        if rain_mm[heaviest] >= HEAVY_MM:
            text += f", heaviest {when([heaviest], days)} with around {number(rain_mm[heaviest])}mm"
        if wet[-1] <= n - 3:
            text += f", before it turns drier from {day_name(wet[-1] + 1, days)}"
        sentences.append(text + ".")

    # 4. Temperature trend: compare the first three days with the last three.
    start, end = sum(highs[:3]) / 3, sum(highs[-3:]) / 3
    if end - start >= TREND_C:
        peak = max(range(n - 3, n), key=lambda i: highs[i])
        warmer = "milder" if highs[peak] < 15 else "warmer"
        sentences.append(f"It turns {warmer} as the week goes on, reaching {number(highs[peak])}°C "
                         f"by {day_name(peak, days)}.")
    elif start - end >= TREND_C:
        low_point = min(range(n - 3, n), key=lambda i: highs[i])
        colder = "colder" if highs[low_point] < 10 else "cooler"
        sentences.append(f"It turns {colder} later on, with highs of just {number(highs[low_point])}°C "
                         f"by {day_name(low_point, days)}.")
    else:
        lo, hi = number(min(highs)), number(max(highs))
        if max(highs) - min(highs) > STEADY_RANGE_C:
            coolest = min(range(n), key=lambda i: highs[i])
            sentences.append(f"Temperatures go up and down, with highs between {lo} and {hi}°C, "
                             f"coolest {when([coolest], days)}.")
        else:
            spread = f"around {hi}°C" if lo == hi else f"between {lo} and {hi}°C"
            sentences.append(f"Temperatures stay fairly steady, with highs {spread}.")

    # 5. Hazards: frost, snow, thunder, fog.
    frost = [i for i in range(n) if lows[i] <= FROST_C]
    if len(frost) >= 5:
        sentences.append(f"Frosty nights for most of the week, with lows down to {number(min(lows))}°C.")
    elif frost:
        coldest = min(lows[i] for i in frost)
        sentences.append(f"Watch out for frost {when(frost, days)}, with lows down to {number(coldest)}°C.")
    hazards = [(THUNDER_CODES, "Thunderstorms could develop"), (FOG_CODES, "Fog may be slow to clear")]
    if precip != "snow":  # if the rain sentence already said snow, don't repeat it
        hazards.insert(0, (SNOW_CODES, "Snow is possible"))
    for code_set, message in hazards:
        hits = [i for i in range(n) if codes[i] in code_set]
        if hits:
            sentences.append(f"{message} {when(hits, days)}.")

    # 6. Wind.
    windy = [i for i in range(n) if wind[i] >= WINDY_MPH]
    if windy:
        strongest = max(wind[i] for i in windy)
        if strongest >= VERY_WINDY_MPH:
            sentences.append(f"Very windy {when(windy, days)}, with winds up to {number(strongest)}mph, so take care.")
        else:
            sentences.append(f"It turns windy {when(windy, days)}, with winds up to {number(strongest)}mph.")
    elif max(wind) < LIGHT_WIND_MPH:
        sentences.append("Winds stay light throughout.")

    # 7. Best day to get outside: lowest rain chance (in 20% bands), then clear or cloudy
    #    over anything else (fog, drizzle, snow...), then warmest, then calmest.
    candidates = dry or list(range(n))
    best = min(candidates, key=lambda i: (rain_chance[i] // 20, codes[i] > 3, -highs[i], wind[i]))
    best_day = day_name(best, days)
    best_weather = labels.get(codes[best], "mixed").lower().replace("clear sky", "clear skies")
    if not dry:
        sentences.append(f"If you need to get outside, {best_day} looks the least wet.")
    elif codes[best] <= 3:  # clear or cloudy, so safe to call it dry
        sentences.append(f"The best day to get outside looks like {best_day}: "
                         f"dry, {best_weather} and {number(highs[best])}°C.")
    else:
        sentences.append(f"The best day to get outside looks like {best_day}, "
                         f"with {best_weather} and {number(highs[best])}°C.")

    paragraph = " ".join(capitalise(s) for s in sentences)
    return textwrap.fill(paragraph, width=75)
