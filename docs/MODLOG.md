# Numbers from your mod's log

`hoi4-live modlog` turns the lines your mod writes with `log =` into time series, milestones, CSV files and one
HTML report. It works for any mod and for long observer runs. It only reads the log and needs no running game.

```sh
hoi4-live modlog --log GAME_LOG --map MAP.json --out FOLDER
```

`game.log` is in the `logs` folder of the game's user folder, on Windows
`Documents\Paradox Interactive\Hearts of Iron IV\logs\game.log`. The game starts it again at each launch, so copy it
or run the command before you start the game again.

## 1. Write the lines

Pick a prefix of your own, then a `kind` and `key=value` pairs. In script this is one `log` effect, for example once
a month for each country you follow:

```
log = "PWR: kind=month tag=[This.GetTag] morale=[?pwr_morale] treasury=[?pwr_treasury]"
```

The game puts the date in front of each line. A sample `game.log`:

```text
[18:02:11][1936.01.01.12][effectbase.cpp:1783]: PWR: kind=month tag=GER morale=50 treasury=120
[18:02:11][1936.01.01.12][effectbase.cpp:1783]: PWR: kind=month tag=FRA morale=55 treasury=90
[18:03:40][1936.02.01.12][effectbase.cpp:1783]: PWR: kind=month tag=GER morale=58 treasury=104
[18:03:40][1936.02.01.12][effectbase.cpp:1783]: PWR: kind=month tag=FRA morale=49 treasury=96
[18:04:20][1936.02.15.12][effectbase.cpp:1783]: PWR: kind=reform tag=GER
[18:05:09][1936.03.01.12][effectbase.cpp:1783]: PWR: kind=month tag=GER morale=66 treasury=81
[18:05:09][1936.03.01.12][effectbase.cpp:1783]: PWR: kind=month tag=FRA morale=41 treasury=103
```

## 2. Say what the lines mean

`pwr.json` reads every line that starts with `PWR:`, keeps `morale` and `treasury` per country and expects Germany to
take its reform:

```json
{
  "name": "pwr",
  "rules": [
    {"name": "pwr", "match": {"prefix": "PWR:"}, "kind_field": "kind",
     "series": [
       {"kinds": ["month"], "field": "morale", "id": "mod.pwr.morale", "entity_field": "tag", "entity_kind": "country"},
       {"kinds": ["month"], "field": "treasury", "id": "mod.pwr.treasury", "entity_field": "tag", "entity_kind": "country"}
     ],
     "event_kinds": ["reform"]}
  ],
  "milestones": [
    {"name": "german_reform", "class": "required",
     "when": {"event": {"rule": "pwr", "kind": "reform", "where": {"tag": "GER"}}}}
  ]
}
```

A metric `id` starts with `mod.`. Series ids, milestone conditions and the other map keys are described at the top of
[game_log.py](../hoi4_live/analytics/importers/game_log.py).

## 3. Run it

```sh
hoi4-live modlog --log game.log --map pwr.json --out report
```

The command prints one line of JSON. Parts of it for the sample above:

```text
"files": ["mod_series.csv", "entity_country_FRA.csv", "entity_country_GER.csv", "milestones.csv"]
"milestones": {"german_reform": "met"}
"points": 12, "series": 4
"unknown_fields": {}, "unknown_kinds": {}
```

`report/report.html` shows the run. `report/entity_country_GER.csv`:

```text
date,hour,timeline,surviving,mod.pwr.morale,mod.pwr.treasury
1936.01.01.12,60759371,0,1,50,120
1936.02.01.12,60760115,0,1,58,104
1936.03.01.12,60760787,0,1,66,81
```

## When something is off

- A missing or empty log, a map that is not JSON and a map with wrong keys end with an error that says what is wrong.
- `unknown_fields` and `unknown_kinds` name what your lines carry and the map does not use.
- `points: 0` comes with a reason in `summary`: no line matched, or the lines have no date in front.
- A second run into the same folder adds a run to its store. Use a new folder to start over.

A ready map for the factory counts of the companion telemetry mod is included: `--map hoi4live_factories`.
`python -m hoi4_live.analytics modlog` is the same command from a checkout.
