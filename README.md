# Social-Simulation

An agent-based social simulation built for our capstone project. A population of agents lives on a grid-based world with buildings, jobs, housing, and regions, and the simulation tracks how their health, wealth, relationships, and movement change turn by turn.

## Features

- **Agents**: individual health, mental health, hunger, wealth, intelligence, jobs, and homes
- **World**: configurable grid with workplaces, schools, grocery stores, hospitals, houses, apartments, and hotels
- **Regions & economy**: four regions across two countries with their own wage and cost-of-living multipliers, job application thresholds, rent, and housing prices
- **Disease**: community cases, spread between neighbouring agents, and per-agent immune systems that are inherited from parents
- **Social life**: relationships, gifts, information sharing, marriage, births, and deaths
- **Migration**: agents can move between regions based on wages, housing prices, unemployment, and social connections
- **Reports**: end-of-run stat card and wealth Gini coefficient graph

## Requirements

- Python 3
- Standard library only (the GUI uses `tkinter`)

## Running

From the `pythonFiles` directory:

```bash
python main.py            # launches the GUI
python main.py --console  # runs in the terminal in batches of steps
```

In console mode you choose how many steps to run per batch. Press `Ctrl+C` to end the run and print the final stat card.

## Configuration

Settings live in `pythonFiles/configs/`:

- `default.json`
- `small.json`
- `large.json`

Each file sets world size, building counts, population size, starting stats, disease chance, job and income values, grocery and hunger rules, stress effects, regions, and migration settings. The GUI includes a config dialog for editing these.

Disease contagiousness is a per-contact infection probability from `0` to `1`. The predefined values are illustrative approximations derived from representative basic reproduction number (R0) estimates using `p = 1 - 1/R0`; this is not a direct epidemiological conversion because R0 also depends on contact patterns and infectious duration.

| Disease | R0 used | Per-contact probability | Reference |
| --- | ---: | ---: | --- |
| Common cold | 2.0* | 0.50 | *Common cold* is caused by many viruses and has no single established R0; this is an illustrative respiratory-virus proxy. |
| COVID-19 | 2.2 | 0.55 | [Li et al., early Wuhan estimate](https://pmc.ncbi.nlm.nih.gov/articles/PMC7121484/) |
| Influenza | 1.28 | 0.22 | [Biggerstaff et al., seasonal influenza systematic review](https://pmc.ncbi.nlm.nih.gov/articles/PMC4169819/) |
| Measles | 15.0 | 0.93 | [Guerra et al., measles systematic review](https://doi.org/10.1016/S1473-3099(17)30307-9); midpoint of the commonly cited 12-18 range |
| Pneumonic plague | 2.4 | 0.58 | [Majumder et al., 2017 Madagascar outbreak](https://pmc.ncbi.nlm.nih.gov/articles/PMC6224036/) |
| Pertussis (whooping cough) | 12.0 | 0.92 | [Anderson & May, classical 12-17 estimate range](https://doi.org/10.1126/science.7063839); 12 is the lower-end illustrative value |
| Chickenpox (varicella) | 5.67 | 0.82 | [Lee et al., South Korea estimate](https://pmc.ncbi.nlm.nih.gov/articles/PMC8475589/) |
| Polio | 1.62 | 0.38 | [Brouwer et al., 2013-14 silent Israel outbreak estimate](https://pmc.ncbi.nlm.nih.gov/articles/PMC6233100/); this outbreak-specific value is not universal |

*The common-cold value is a generic illustrative proxy, not a measured disease-specific R0.*

Disease health damage values are illustrative simulation parameters, not clinical outcomes. Each value is an annual reference amount and is prorated by `time_step_days / 365.25`, so changing the time step does not multiply the annual damage. Disease damage is captured before immune repair for that step, including infections that resolve during the step. Hospital admission requires an active infection and health at or below `hospitalization_health_threshold` (default `25`); while hospitalized, disease damage is reduced by `hospital_disease_damage_reduction` (default `0.25`). Hospital stays end when immune repair clears all active infections. Baseline immune repair proceeds at the same rate in and out of hospital: 0.5 bit per elapsed day after a two-day delay, shared fairly across concurrent active infections.

Vaccines are researched by healthy hospital workers; `vaccine_research_rate` controls progress per worker intelligence point, per turn, for each disease vaccine (default `0.0001`). Available vaccines are offered when agents enter a hospital. Agents with distrust above `vaccine_distrust_threshold` (default `0.5`), or with an active or pending infection of that disease, do not accept it. Vaccination lasts 365 elapsed days and blocks contact-based transmission of that disease while active at the start of a turn; random community introductions are not blocked. If an infection occurs while vaccinated, disease health damage is halved and immune repair receives a 0.5-bit-per-day bonus for that disease after the existing two-day delay. Severity and repair benefits apply only during the remaining vaccine-protection period, including when a time step crosses the expiry date.

The simulation currently uses nearby contacts for every disease. It does not distinguish transmission routes such as polio's fecal-oral spread or model disease-specific infectious periods; R0-derived contact probabilities are therefore illustrative settings, not epidemiological forecasts.

The custom disease builder lets users enter either a `0`-`1` per-contact probability or an R0 value (at least `1`); when R0 is selected, it calculates and saves the corresponding probability using the approximation above.

## Tests

From the repository root:

```bash
python -m unittest discover -s pythonFiles/tests
```

## Project structure

```
pythonFiles/
├── main.py         # entry point (GUI or console)
├── world.py        # grid, buildings, regions, prices
├── population.py   # agent population, relationships, births, reports
├── agent.py        # individual agent behaviour
├── disease.py      # diseases and immune systems
├── migration.py    # region-to-region movement
├── config.py       # loads and validates settings
├── configs/        # JSON presets
├── ui/             # tkinter GUI (main window, config dialog, theme)
└── tests/          # unit tests
```

## Roadmap

- More agent and environment parameters for a realistic society
- Generational inheritance of genes and conditions
- Condition / chance / decision model
- Richer agent-to-agent and agent-to-environment interactions
- More stats in the UI
