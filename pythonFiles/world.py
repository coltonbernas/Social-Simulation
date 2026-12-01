import json
import random
import math
from pathlib import Path

try:
    from .simulation_log import simulation_log, performance_setting
except ImportError:
    try:
        from pythonFiles.simulation_log import simulation_log, performance_setting
    except ImportError:
        from simulation_log import simulation_log, performance_setting

EVENT_LIST_NAMES = (
    "house_events",
    "hospital_events",
    "grocery_events",
    "school_events",
    "building_entries",
    "job_application_events",
    "hiring_events",
    "job_quit_events",
    "death_events",
    "communication_events",
    "relationship_events",
    "birth_events",
    "money_transfer_events",
    "disease_events",
    "migration_events",
)

# Shared path to the default config
DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent / "configs" / "default.json"

try:
    from pythonFiles.config import (
        grid_rows, grid_cols, building_counts, job_income_per_year, job_names,
        type_1_income_per_year, type_2_income_per_year,
        grocery_food_cost,
    )
except ImportError:
    try:
        from .config import (
            grid_rows, grid_cols, building_counts, job_income_per_year, job_names,
            type_1_income_per_year, type_2_income_per_year,
            grocery_food_cost,
        )
    except ImportError:
        from config import (
            grid_rows, grid_cols, building_counts, job_income_per_year, job_names,
            type_1_income_per_year, type_2_income_per_year,
            grocery_food_cost,
        )

REGION_SPLIT_ROWS = 2 #REGIONS VERTICALLY
REGION_SPLIT_COLS = 2 #REGIONES SIDE BY SIDE


class World:
    def __init__(self, config=None, rows=None, cols=None, buildings=None):
        # 1. Load config dictionary from file if not explicitly supplied
        if config is None:
            try:
                with open(DEFAULT_CONFIG_PATH, "r", encoding="utf-8") as f:
                    config = json.load(f)
            except Exception:
                config = {}

        self.config = config

        # 2. Extract world grid parameters (supports nested dict or flat JSON fallback)
        world_cfg = config.get("World Settings", config) if isinstance(config, dict) else {}
        self.rows = rows if rows is not None else world_cfg.get("rows", grid_rows)
        self.cols = cols if cols is not None else world_cfg.get("cols", grid_cols)

        self.grid = [[0 for _ in range(self.cols)] for _ in range(self.rows)]
        self.agent_grid = [[0 for _ in range(self.cols)] for _ in range(self.rows)]

        # 3. Extract building counts parameter
        if buildings is None:
            # Check nested dictionary path, flat dict path, or fallback to config.py
            raw_counts = config.get("Building Counts", config.get("building_counts", building_counts))
            requested_counts = dict(raw_counts)
        else:
            # Preserve older World(buildings=N) constructor behavior
            names = tuple(building_counts)
            requested_counts = {name: 0 for name in names}
            for index in range(buildings):
                name = names[index % len(names)]
                requested_counts[name] += 1

        self.building_count = sum(requested_counts.values())
        if self.building_count > self.rows * self.cols:
            raise ValueError("Total building count cannot exceed the number of grid cells")

        self.building_jobs = {}
        self.job_capacities = {}
        self.workplace_occupants = {}
        self.job_opening_versions = {}
        self.school_occupants = {}
        self.grocery_stores = set()
        self.grocery_occupants = {}
        self.hospitals = set()
        self.hospital_occupants = {}
        self.houses = {}
        self.house_residents = {}
        self.house_owners = {}
        self.agent_lookup = {}

        self.house_events = []
        self.hospital_events = []
        self.grocery_events = []
        self.school_events = []
        self.building_entries = []
        self.job_application_events = []
        self.hiring_events = []
        self.job_quit_events = []
        self.death_events = []
        self.communication_events = []
        self.relationship_events = []
        self.birth_events = []
        self.money_transfer_events = []
        self.disease_events = []
        self.migration_events = []
        self.event_generation = {name: 0 for name in EVENT_LIST_NAMES}
        try:
            from .disease import DISEASES, refresh_diseases
        except ImportError:
            try:
                from pythonFiles.disease import DISEASES, refresh_diseases
            except ImportError:
                from disease import DISEASES, refresh_diseases
        refresh_diseases()
        self.vaccine_progress = {d_id: 0.0 for d_id in DISEASES}
        self.available_vaccines = set()

        # 10. Register custom diseases from config
        custom_diseases = config.get("Custom Diseases", {})
        if isinstance(custom_diseases, dict) and custom_diseases:
            try:
                from .disease import register_custom_disease, DISEASE_ORDER
            except ImportError:
                try:
                    from pythonFiles.disease import register_custom_disease, DISEASE_ORDER
                except ImportError:
                    from disease import register_custom_disease, DISEASE_ORDER
            for d_id, d_info in custom_diseases.items():
                register_custom_disease(
                    d_info.get("name", d_id),
                    d_info.get("pattern", ""),
                    contagiousness=(
                        None if d_info.get("r0_estimate") is not None
                        else d_info.get("contagiousness", 0.5)
                    ),
                    r0_estimate=d_info.get("r0_estimate"),
                    health_damage_per_year=d_info.get(
                        "health_damage_per_year",
                        d_info.get("health_damage_per_turn", 1.0),
                    ),
                )
            # Re-initialize vaccine progress to include new diseases
            self.vaccine_progress = {d_id: 0.0 for d_id in DISEASES}
            # Ensure DISEASE_ORDER is stable
            global_disease_order = DISEASE_ORDER
            global_disease_order.sort()

        self.build_regions(config.get("Regions", {}) if isinstance(config, dict) else {})
        self.place_buildings(requested_counts)
        self._build_building_indexes()
        self.turnNo = 0
        self.time_step_days = 365.25
        self.duration_days = None
        self.elapsed_days = 0.0
        self._house_cost_cache = {}

    @property
    def open_jobs(self):
        return sum(
            self.job_capacities[location] - len(self.building_jobs[location])
            for locations in self.open_job_locations_by_region.values()
            for location in locations
        )

    def record_event(self, list_name, event):
        """Append an event and keep the history list within the configured bound."""
        events = getattr(self, list_name)
        events.append(event)
        if list_name in self.event_generation:
            self.event_generation[list_name] += 1
        max_history = performance_setting(self, "max_event_history", 5000)
        if (isinstance(max_history, int) and not isinstance(max_history, bool)
                and max_history > 0 and len(events) > max_history):
            del events[:-max_history]

    def events_since(self, list_name, previous_generation):
        """Return events added since a prior generation counter snapshot."""
        current = self.event_generation.get(list_name, 0)
        delta = current - previous_generation
        if delta <= 0:
            return []
        events = getattr(self, list_name)
        if delta >= len(events):
            return list(events)
        return events[-delta:]

    def sync_open_job(self, location):
        """Keep the regional open-job index aligned with current vacancies."""
        holders = self.building_jobs.get(location)
        capacity = self.job_capacities.get(location)
        if holders is None or capacity is None:
            return
        region_id = self.region_of(*location)
        bucket = self.open_job_locations_by_region.setdefault(region_id, set())
        if len(holders) < capacity:
            bucket.add(location)
        else:
            bucket.discard(location)

    def open_jobs_in_region(self, region_id):
        """Return workplace locations in a region that still have vacancies."""
        return self.open_job_locations_by_region.get(region_id, ())

    def can_accept_application(self, agents):
        return any(
            len(self.building_jobs[location]) < self.job_capacities[location]
            and any(
                agent.can_apply_for_type(self.grid[location[0]][location[1]], self)
                and agent.applied_buildings.get(location)
                != self.job_opening_versions[location]
                for agent in agents
            )
            for locations in self.open_job_locations_by_region.values()
            for location in locations
        )

    def hospital_patient_capacity(self, location):
        """Return configured beds from the base and employed doctors at a hospital."""
        base_capacity = max(0, int(self._setting(
            "Health & Disease", "hospital_base_patient_capacity", 6
        )))
        beds_per_doctor = max(0, int(self._setting(
            "Health & Disease", "hospital_patients_per_doctor", 2
        )))
        doctor_limit = max(0, int(self._setting(
            "Health & Disease", "hospital_max_doctors_for_capacity", 2
        )))
        doctor_count = min(
            doctor_limit, len(self.building_jobs.get(location, ()))
        )
        return base_capacity + beds_per_doctor * doctor_count

    def hospital_patient_count(self, location):
        """Count living agents currently admitted at a hospital."""
        count = 0
        for agent_id in self.hospital_occupants.get(location, ()):
            agent = self.agent_lookup.get(agent_id)
            if agent is not None and agent.health > 0 and agent.hospitalized_at == location:
                count += 1
        return count

    def hospital_has_patient_capacity(self, location):
        return (location in self.hospitals
                and self.hospital_patient_count(location)
                < self.hospital_patient_capacity(location))

    def has_school_activity(self, agents):
        return any(
            agent.schooling_at is not None or agent.can_seek_school(self)
            for agent in agents
        )

    def has_grocery_activity(self, agents):
        return any(agent.can_buy_food(self) for agent in agents)

    def reopen_job(self, location, former_holder, reason="left the job"):
        """Vacate a job and notify agents that its opening is available again."""
        holders = self.building_jobs.get(location)
        if holders is None or former_holder.id not in holders:
            return False
        holders.remove(former_holder.id)
        self.job_opening_versions[location] += 1
        self.sync_open_job(location)
        event = {
            "turn": self.turnNo + 1,
            "agent_id": former_holder.id,
            "job": former_holder.job,
            "position": location,
            "reason": reason,
        }
        self.record_event("job_quit_events", event)
        simulation_log(self, "Agent {} {}; the {} at ({}, {}) is open again. "
              "Agents previously rejected here may reapply.".format(
            former_holder.id, reason, former_holder.job,
            location[0], location[1]
        ))
        return True

    def build_regions(self, region_cfg):
        """Split the grid into blocks; each block is a region with its own economy."""
        self.region_block_h = math.ceil(self.rows / REGION_SPLIT_ROWS)
        self.region_block_w = math.ceil(self.cols / REGION_SPLIT_COLS)
        configured = [(name, vals) for name, vals in region_cfg.items()
                      if isinstance(vals, dict)]
        self.regions = []
        for index in range(REGION_SPLIT_ROWS * REGION_SPLIT_COLS):
            block_row, block_col = divmod(index, REGION_SPLIT_COLS)
            if index < len(configured):
                name, vals = configured[index]
            else:
                name, vals = "Region {}".format(index + 1), {}
            self.regions.append({
                "id": index,
                "name": name,
                "country": vals.get("country", "Country 1"),
                "block_row": block_row,
                "block_col": block_col,
                "row_start": block_row * self.region_block_h,
                "row_end": min(self.rows, (block_row + 1) * self.region_block_h) - 1,
                "col_start": block_col * self.region_block_w,
                "col_end": min(self.cols, (block_col + 1) * self.region_block_w) - 1,
                "wage_multiplier": vals.get("wage_multiplier", 1.0),
                "cost_multiplier": vals.get("cost_of_living_multiplier", 1.0),
                # Live values, refreshed by update_region_stats() every turn.
                "housing_price_factor": 1.0,
                "population": 0,
                "avg_wealth": 0.0,
                "employed": 0,
                "job_seekers": 0,
                "open_jobs": 0,
                "house_count": 0,
                "economy_score": 0.5,
                "immigrants": 0,
                "emigrants": 0,
                "tax_rate": vals.get("tax_rate", 0.0),
                "home_quality": vals.get("home_quality", 1.0),
                "tension": 0.0,
                "rich_share": 0.0,
                "treasury": 0,
                "tax_collected": 0,
            })
        for region in self.regions:
            simulation_log(self, "Region {} '{}' ({}): rows {}-{}, cols {}-{}; wage x{}, cost of living x{}".format(
                region["id"], region["name"], region["country"],
                region["row_start"], region["row_end"],
                region["col_start"], region["col_end"],
                region["wage_multiplier"], region["cost_multiplier"]))

    def region_of(self, row, col):
        """Return the id of the region containing this grid cell."""
        block_row = min(row // self.region_block_h, REGION_SPLIT_ROWS - 1)
        block_col = min(col // self.region_block_w, REGION_SPLIT_COLS - 1)
        return block_row * REGION_SPLIT_COLS + block_col

    def region_cells(self, region):
        return [(r, c)
                for r in range(region["row_start"], region["row_end"] + 1)
                for c in range(region["col_start"], region["col_end"] + 1)]

    def place_buildings(self, counts):
        requested_types = []
        names_to_types = {
            "type_1_workplace": 1,
            "type_2_workplace": 2,
            "school": 3,
            "grocery_store": 4,
            "hospital": 5,
            "budget_house": 6,
            "premium_house": 7,
            "type_3_workplace": 8,
            "type_4_workplace": 9,
            "type_5_workplace": 10,
            "apartment_building": 11,
            "hotel": 12,
        }
        for name, building_type in names_to_types.items():
            if name in counts:
                requested_types.extend([building_type] * counts[name])

        # Give each region its own compact city: services and workplaces cluster
        # near the middle, while homes favor the outer neighborhoods.
        free_cells = {(r, c) for r in range(self.rows) for c in range(self.cols)}
        placed = []
        region_building_counts = {region["id"]: 0 for region in self.regions}
        neighborhood_house_counts = {
            region["id"]: [0, 0] for region in self.regions
        }

        def neighborhood_centers(region):
            row_span = region["row_end"] - region["row_start"]
            col_span = region["col_end"] - region["col_start"]
            return (
                (region["row_start"] + row_span * 0.25,
                 region["col_start"] + col_span * 0.25),
                (region["row_start"] + row_span * 0.75,
                 region["col_start"] + col_span * 0.75),
            )

        def place(building_type, region):
            cells = [cell for cell in self.region_cells(region) if cell in free_cells]
            if not cells:
                return False
            center_row = (region["row_start"] + region["row_end"]) / 2
            center_col = (region["col_start"] + region["col_end"]) / 2
            # Keep workplaces, hospitals, and grocery stores in the compact
            # downtown core, with schools and homes near residential clusters.
            if building_type in (1, 2, 4, 5, 8, 9, 10, 12):
                candidates = [cell for cell in cells
                              if max(abs(cell[0] - center_row),
                                     abs(cell[1] - center_col)) <= 1.5]
            elif building_type == 3:
                centers = neighborhood_centers(region)
                service_distances = {
                    cell: min(abs(cell[0] - row) + abs(cell[1] - col)
                              for row, col in centers)
                    for cell in cells
                }
                candidates = [cell for cell in cells if service_distances[cell] <= 2]
                candidates.sort(key=lambda cell: service_distances[cell])
                if candidates:
                    nearest_distance = service_distances[candidates[0]]
                    candidates = [cell for cell in candidates
                                  if service_distances[cell] <= nearest_distance + 1]
            else:
                centers = neighborhood_centers(region)
                cluster_counts = neighborhood_house_counts[region["id"]]
                neighborhood_index = min(
                    range(len(centers)), key=lambda index: cluster_counts[index]
                )
                row, col = centers[neighborhood_index]
                candidates = [cell for cell in cells
                              if abs(cell[0] - row) + abs(cell[1] - col) <= 2
                              and max(abs(cell[0] - center_row),
                                      abs(cell[1] - center_col)) > 1.5]
                if not candidates:
                    candidates = [cell for cell in cells
                                  if max(abs(cell[0] - center_row),
                                         abs(cell[1] - center_col)) > 1.5]
                candidates.sort(key=lambda cell: abs(cell[0] - row) + abs(cell[1] - col))
                if candidates:
                    nearest_distance = abs(candidates[0][0] - row) + abs(candidates[0][1] - col)
                    candidates = [cell for cell in candidates
                                  if abs(cell[0] - row) + abs(cell[1] - col)
                                  <= nearest_distance + 1]
            selected = random.choice(candidates or cells)
            free_cells.remove(selected)
            placed.append((building_type, selected))
            region_building_counts[region["id"]] += 1
            if building_type in (6, 7, 11):
                centers = neighborhood_centers(region)
                selected_neighborhood = min(
                    range(len(centers)),
                    key=lambda index: abs(selected[0] - centers[index][0])
                    + abs(selected[1] - centers[index][1]),
                )
                neighborhood_house_counts[region["id"]][selected_neighborhood] += 1
            return True

        # Seed each downtown with a mix of requested major uses before filling
        # in the extra Type 1 workplaces and other buildings.
        for region in self.regions:
            for wanted in (1, 2, 4, 5, 6, 8, 9, 10, 11, 12):
                if wanted in requested_types and place(wanted, region):
                    requested_types.remove(wanted)

        # Distribute remaining buildings across regions, balancing their total
        # counts before selecting a downtown or residential location.
        random.shuffle(requested_types)
        for building_type in requested_types:
            available_regions = [
                region for region in self.regions
                if any(cell in free_cells for cell in self.region_cells(region))
            ]
            if not available_regions:
                break
            least_built = min(region_building_counts[region["id"]]
                              for region in available_regions)
            balanced_regions = [region for region in available_regions
                                if region_building_counts[region["id"]] == least_built]
            place(building_type, random.choice(balanced_regions))

        for building_type, location in placed:
            row, col = location
            self.grid[row][col] = building_type
            if building_type == 3:
                self.school_occupants[location] = set()
            elif building_type == 4:
                self.grocery_stores.add(location)
                self.grocery_occupants[location] = set()
            elif building_type == 5:
                self.hospitals.add(location)
                self.hospital_occupants[location] = set()
            elif building_type in (6, 7, 11, 12):
                self.houses[location] = set()
                self.house_residents[location] = set()
            if building_type in (1, 2, 4, 5, 8, 9, 10):
                capacity = {1: 1, 2: 1, 4: 2, 5: max(0, int(self._setting(
                    "Health & Disease", "hospital_max_doctors_for_capacity", 2
                ))), 8: 2, 9: 3, 10: 1}[building_type]
                self.building_jobs[location] = set()
                self.job_capacities[location] = capacity
                self.workplace_occupants[location] = set()
                self.job_opening_versions[location] = 0

    def region_distance(self, first_id, second_id):
        """Distance between two regions, in region blocks."""
        first, second = self.regions[first_id], self.regions[second_id]
        return (abs(first["block_row"] - second["block_row"])
                + abs(first["block_col"] - second["block_col"]))

    def _build_building_indexes(self):
        """Cache fixed building locations by type and region after world setup."""
        by_type = {}
        by_region = {region["id"]: {} for region in self.regions}
        for row in range(self.rows):
            for col in range(self.cols):
                building_type = self.grid[row][col]
                if not building_type:
                    continue
                location = (row, col)
                by_type.setdefault(building_type, []).append(location)
                region_id = self.region_of(row, col)
                by_region[region_id].setdefault(building_type, []).append(location)

        self.building_locations_by_type = {
            building_type: tuple(locations)
            for building_type, locations in by_type.items()
        }
        self.building_locations_by_region = {
            region_id: {
                building_type: tuple(locations)
                for building_type, locations in type_map.items()
            }
            for region_id, type_map in by_region.items()
        }
        self.job_buildings_by_region = {
            region_id: tuple(
                location
                for building_type in (1, 2, 4, 5, 8, 9, 10)
                for location in by_region[region_id].get(building_type, ())
            )
            for region_id in by_region
        }
        self.open_job_locations_by_region = {
            region_id: set(locations)
            for region_id, locations in self.job_buildings_by_region.items()
        }

    def buildings_of_type(self, building_type, region_id=None):
        """Return cached locations for a building type, optionally by region."""
        if region_id is None:
            return self.building_locations_by_type.get(building_type, ())
        return self.building_locations_by_region.get(region_id, {}).get(
            building_type, ()
        )

    def same_country(self, first_id, second_id):
        return self.regions[first_id]["country"] == self.regions[second_id]["country"]

    def update_region_stats(self, agents, reprice=True):
        """Refresh every region's statistics; optionally move housing prices toward demand."""
        min_age = self._setting("Migration", "min_age", 18)
        sensitivity = self._setting("Regional Economy", "price_sensitivity", 0.5)
        baseline = self._setting("Regional Economy", "baseline_people_per_house", 0.5)
        smoothing = self._setting("Regional Economy", "price_smoothing", 0.3)
        floor = self._setting("Regional Economy", "price_floor", 0.6)
        ceiling = self._setting("Regional Economy", "price_ceiling", 2.5)
        w_wage = self._setting("Regional Economy", "wage_weight", 0.4)
        w_jobs = self._setting("Regional Economy", "job_weight", 0.4)
        w_wealth = self._setting("Regional Economy", "wealth_weight", 0.2)
        wealth_ref = max(1, self._setting("Regional Economy", "wealth_reference", 1000))
        weight_total = (w_wage + w_jobs + w_wealth) or 1.0
        rich_line = self._setting("Migration", "rich_wealth_threshold", 3000)
        rich_line = self._setting("Migration", "rich_wealth_threshold", 3000)

        residents = {region["id"]: [] for region in self.regions}
        for agent in agents:
            residents[agent.region].append(agent)
        house_counts = dict.fromkeys(residents, 0)
        for location in self.houses:
            house_counts[self.region_of(*location)] += 1
        open_jobs = dict.fromkeys(residents, 0)
        for location, holders in self.building_jobs.items():
            open_jobs[self.region_of(*location)] += self.job_capacities[location] - len(holders)

        for region in self.regions:
            rid = region["id"]
            people = residents[rid]
            adults = [a for a in people if a.age >= min_age]
            count = len(people)
            region["population"] = count
            region["avg_wealth"] = sum(a.wealth for a in people) / count if count else 0.0
            region["employed"] = sum(1 for a in people if a.job)
            region["job_seekers"] = sum(1 for a in adults if not a.job)
            region["open_jobs"] = open_jobs[rid]
            region["house_count"] = house_counts[rid]
            region["rich_share"] = (
                sum(1 for a in people if a.wealth >= rich_line) / count if count else 0.0)

            if reprice:
                # Housing demand: more people per house building pushes prices up.
                demand = count / max(1, house_counts[rid])
                target = 1.0 + sensitivity * (demand - baseline)
                target = max(floor, min(ceiling, target))
                region["housing_price_factor"] += smoothing * (
                    target - region["housing_price_factor"])

            real_wage = region["wage_multiplier"] / (
                region["cost_multiplier"] * region["housing_price_factor"])
            wage_score = max(0.0, min(1.0, real_wage / 1.5))
            job_score = region["open_jobs"] / (region["open_jobs"] + region["job_seekers"] + 1.0)
            wealth_score = region["avg_wealth"] / (region["avg_wealth"] + wealth_ref)
            region["economy_score"] = (
                w_wage * wage_score + w_jobs * job_score + w_wealth * wealth_score
            ) / weight_total

    def _setting(self, category, key, fallback):
        """Read a value from the nested config.json, falling back to config.py."""
        section = self.config.get(category, {}) if isinstance(self.config, dict) else {}
        if isinstance(section, dict) and key in section:
            return section[key]
        return self.config.get(key, fallback)

    def income_for(self, job, region_id):
        building_type = next((kind for kind, title in {
            1: "Type 1 job", 2: "Type 2 job", 4: "Grocery Store job",
            5: "Hospital job", 8: "Type 3 job", 9: "Type 4 job", 10: "Type 5 job",
        }.items() if title == job), None)
        if building_type is None:
            return 0
        base = self.job_income_per_year(building_type)
        days = getattr(self, "time_step_days", 1.0)
        return int(round(base * days / 365.25 * self.regions[region_id]["wage_multiplier"]))

    def job_name(self, building_type):
        return job_names[building_type]

    def job_type(self, job):
        return next((building_type for building_type, name in job_names.items()
                     if name == job), None)

    def job_income_per_year(self, building_type):
        key = {1: "type_1_income_per_year", 2: "type_2_income_per_year",
               4: "grocery_store_income_per_year", 5: "hospital_income_per_year",
               8: "type_3_income_per_year", 9: "type_4_income_per_year",
               10: "type_5_income_per_year"}[building_type]
        economy = self.config.get("Economy & Jobs", {})
        if key in economy:
            return economy[key]
        if building_type in (1, 2):
            legacy_key = "type_{}_income_per_turn".format(building_type)
            if legacy_key in economy:
                return economy[legacy_key] * 365.25
        return job_income_per_year[building_type]

    def job_application_threshold(self, building_type):
        key = {
            1: "type_1_application_threshold",
            2: "type_2_application_threshold",
            4: "grocery_store_application_threshold",
            5: "hospital_application_threshold",
            8: "type_3_application_threshold",
            9: "type_4_application_threshold",
            10: "type_5_application_threshold",
        }[building_type]
        economy = self.config.get("Economy & Jobs", {})
        if key in economy:
            return economy[key]
        annual_income = self.job_income_per_year(building_type)
        return max(50, min(90, 60 + (annual_income - 36525) * 13 / (91312 - 36525)))

    def house_cost(self, house_type, region_id):
        region = self.regions[region_id]
        price_factor = region.get("housing_price_factor", 1.0)
        cache_key = (house_type, region_id, price_factor)
        cached = self._house_cost_cache.get(cache_key)
        if cached is not None:
            return cached
        house_prices = {
            6: ("budget_house_cost", 300),
            7: ("premium_house_cost", 700),
        }
        if house_type in (11, 12):
            key = "apartment_rent_per_day" if house_type == 11 else "hotel_rent_per_day"
            daily_rate = self._setting("Economy & Jobs", key, 200 if house_type == 11 else 100)
            base = daily_rate * 4
        else:
            key, fallback = house_prices[house_type]
            base = self._setting("Economy & Jobs", key, fallback)
        cost = int(round(base * region["cost_multiplier"]
                         * price_factor
                         * region.get("home_quality", 1.0)))
        self._house_cost_cache[cache_key] = cost
        return cost

    def collect_tax(self, region_id, gross):
        """Take income tax from a wage and put it in the region's treasury."""
        region = self.regions[region_id]
        tax = int(round(gross * region.get("tax_rate", 0.0)))
        region["tax_collected"] += tax
        region["treasury"] += tax
        return tax

    def distribute_welfare(self, agents):
        """Each region pays unemployed adults from its treasury until it runs out."""
        share = self._setting("Economy & Jobs", "welfare_per_unemployed", 20)
        min_age = self._setting("Migration", "min_age", 18)
        by_region = {region["id"]: [] for region in self.regions}
        for agent in agents:
            if agent.age >= min_age and agent.job is None:
                by_region[agent.region].append(agent)
        for region in self.regions:
            for agent in by_region[region["id"]]:
                pay = min(share, region["treasury"])
                if pay <= 0:
                    break
                region["treasury"] -= pay
                agent.wealth += pay

    def register_house_resident(self, location, agent_id):
        """Track permanent household membership separately from tile occupancy."""
        residents = self.house_residents.setdefault(location, set())
        residents.add(agent_id)

    def unregister_house_resident(self, location, agent_id):
        residents = self.house_residents.get(location)
        if residents is not None:
            residents.discard(agent_id)

    def can_accept_resident(self, location, agent=None):
        """Allow up to six household members, limited to the owner's family/partner."""
        owner_id = self.house_owners.get(location)
        # house_residents tracks who lives here; houses tracks who is currently on the tile.
        if len(self.house_residents.get(location, ())) >= 6:
            return False
        if owner_id is None or agent is None:
            return True
        return (agent.id == owner_id
                or agent.dating_partner_id == owner_id
                or owner_id in agent.parent_ids)

    def food_cost(self, region_id, agent=None):
        base = self._setting("Grocery & Needs", "grocery_food_cost", grocery_food_cost)
        days = getattr(self, "time_step_days", 1.0)
        cost = base * days * self.regions[region_id]["cost_multiplier"]
        if agent is not None and agent.job == "Grocery Store job":
            cost *= 0.75
        return int(round(cost))

    def update_housing_prices(self, agents):
        """More people per house than average -> higher housing prices in that region."""
        sensitivity = self._setting("Migration", "housing_price_sensitivity", 0.3)
        people = [0] * len(self.regions)
        houses = [0] * len(self.regions)
        for agent in agents:
            people[agent.region] += 1
        for location in self.houses:
            houses[self.region_of(*location)] += 1
        overall = sum(people) / max(1, sum(houses))
        for region in self.regions:
            density = people[region["id"]] / max(1, houses[region["id"]])
            ratio = density / overall if overall else 1.0
            region["housing_price_factor"] = max(0.5, min(2.0, 1 + sensitivity * (ratio - 1)))

