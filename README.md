# Weather-Aware Truck Routing

**Live: https://routes.shakaib.dev**

Enter an origin, a destination, a departure time and a load. The app finds three routes, checks the weather each truck would meet at every checkpoint **at the time it gets there**, and recommends one.

Django does the routing, weather, risk rules and ranking. React shows the result on a map with a heatmap that moves through the next 48 hours.

## Run it

You need Python 3.12 with [uv](https://docs.astral.sh/uv/) and Node 24. No API keys and no database.

```bash
cd frontend && npm ci && npm run build && cd ..
cd backend && uv sync && DEBUG=1 uv run python manage.py runserver
```

Open http://127.0.0.1:8000. For live reload of the interface, also run `npm run dev` in `frontend`.

Tests:

```bash
cd backend && uv run python manage.py test
cd frontend && npm test
```

Or as one container: `docker build -t truck-routing . && docker run -p 8000:8000 truck-routing`

## How a trip is worked out

1. **Three routes** (`trips/routing.py`). Valhalla's truck profile gets the gross weight (35,000 lb for the empty truck plus the load) and a top speed of 65 mph. If it knows fewer than three routes, the app asks for routes over big roads to the left and right of the main one. Near copies, long detours and out-and-back trips are dropped.
2. **Checkpoints** (`trips/planner.py`). One every 10, 25 or 50 miles, plus the destination. The time of arrival comes from the driving times of the routing service, road by road. Legal rest stops can be added: 30 minutes after 8 hours of driving, 10 hours after 11. They appear between the checkpoints in the table.
3. **Weather** (`trips/weather.py`). Hourly forecasts from Open-Meteo for all checkpoints of all routes in one go.
4. **Risk** (`trips/risk.py`). The table and the load rules of the brief. The load rules only move the wind limits, so there is one function for everything. A checkpoint gets the worst of its wind, rain and snow class.
5. **Recommendation** (`trips/planner.py`, `rank`). Fewest severe miles, then fewest high miles, then the lowest average risk, then the shortest time. The sentence under the recommendation comes from the same function that ranks the routes, so the two can't disagree. A best route that still has severe miles comes with a warning.

## Decisions the brief left open

| Question | Answer |
| --- | --- |
| A route with No Travel miles | It can't be driven, so it ranks below every route that can. If all three have some, the app says not to leave. |
| Which class for 0.25 in/hr of rain, which is in two bands? | The worse one. |
| 34.6 mph is between two bands | Values are rounded the way the table states them (whole mph, 0.01 in of rain, 0.1 in of snow) before they are classified, so the class always fits the number on the screen. |
| Miles per class | A checkpoint stands for the road up to halfway to its neighbours, so the miles add up to the route. |
| When is the average risk lower? | From 0.1 on. The same 25 windy miles give a longer road the lower average, and that alone is no reason to drive two hours more. Below 0.1 the faster route wins. |
| Wind or gusts? | The class uses the sustained wind. Gusts are shown with each checkpoint. |
| Rain between two hours | Open-Meteo stamps a rain total at the end of its hour, so 1:30 PM uses the 2 PM value. Wind is a reading on the hour and is interpolated. |
| Missing forecast | An error message, never "low risk". |

## The heatmap

The server returns a grid of at most 180 places around the routes with one risk score per hour. The browser works out once which grid cells every pixel depends on. Moving the slider then only mixes two hours per cell and four cells per pixel, on a 320-pixel canvas that the graphics card stretches over the map. The truck markers and the heatmap are updated outside React, so React only renders the slider itself while it moves.

The colour of the slider itself shows the risk the selected truck meets at each hour.

## Limits

- Checkpoints every 25 or 50 miles can miss a short stretch of strong wind. If the best route has severe miles, the app says so and suggests checking every 10.
- The public truck routing server stops at about 930 miles, side points included, so the app uses it for trips up to 830 miles as the crow flies. Longer trips use OSRM, which has no truck profile; the app says so when that happens.
- The free weather service allows 600 places a minute and 10,000 a day. On very long trips, neighbouring checkpoints share a forecast to stay within that. Forecasts are kept for 30 minutes and routes for a day.
- Forecasts reach 16 days ahead.

Map: [OpenFreeMap](https://openfreemap.org), data © OpenStreetMap contributors. Routing: [Valhalla](https://valhalla.github.io/valhalla/) and [OSRM](https://project-osrm.org). Weather: [Open-Meteo](https://open-meteo.com). Place search: [Photon](https://photon.komoot.io).
