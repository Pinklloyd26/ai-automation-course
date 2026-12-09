# 03 · Weather forecast

Asks for a location and prints today's weather plus the next 6 days.

```powershell
python 03-weather-forecast\scripts\weather_forecast.py
```

- Type a place name, e.g. `Wells`. If several places match, pick one from the list
  (biggest places are listed first).
- Add a hint after a comma to be specific: `Wells, Somerset`, `Wells, UK`, `Paris, France`.
  It also works without the comma: `Glasgow Scotland`.
- Typos are caught: `Glasgw`, `Edinbrugh`, `Westonsupermare` get a "Did you mean…?" list.
  (It struggles if the typo is in the first few letters, e.g. `Abredeen`.)
- Every list has `0. None of these, search again`, and if nothing is found it asks again.
- You can also give the location up front: `python 03-weather-forecast\scripts\weather_forecast.py "Wells, UK"`

**Shows per day:** weather description, high and low temperature (°C), chance of rain,
rainfall (mm) and strongest wind (mph).

**The week ahead:** under the table, `weather_summary.py` writes a short summary in the style of a weather report.
There's no AI involved: rules spot the patterns (wet spells, temperature trend, frost, snow, fog,
thunder, wind, the best day) and choose sentence templates to match. The thresholds, such as what counts
as windy or frosty, are named settings at the top of that file, so the wording is easy to tune.

**Data source:** [Open-Meteo](https://open-meteo.com), free with no account or API key.
Each run makes two requests: one to find the place, one to get the 7-day forecast.
Open-Meteo's free tier is for non-commercial use; check their terms before using it in a business process.
