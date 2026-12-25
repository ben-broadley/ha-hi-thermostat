// Edits the weekly schedule kept inside a Hi Thermostat.
//   type: custom:hi-thermostat-schedule-card
//   entity: climate.bathroom
//   zone: 1            # or 2
//   name: Bathroom     # optional
const WEEK = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
const LABEL = { mon: "Mon", tue: "Tue", wed: "Wed", thu: "Thu", fri: "Fri", sat: "Sat", sun: "Sun" };
const GROUPS = { five_two: [WEEK.slice(0, 5), WEEK.slice(5)], seven_day: WEEK.map((d) => [d]) };
const PERIODS = {
  wake: ["Wake", "mdi:weather-sunset-up"],
  leave: ["Leave", "mdi:home-export-outline"],
  return: ["Return", "mdi:home-import-outline"],
  sleep: ["Sleep", "mdi:weather-night"],
};
const minutes = (time) => Number(time.slice(0, 2)) * 60 + Number(time.slice(3, 5));
const copy = (value) => JSON.parse(JSON.stringify(value));

const STYLE = `
  ha-card { padding: 12px; display: flex; flex-direction: column; gap: 12px; }
  .head { display: flex; align-items: center; gap: 12px; }
  .shape { width: 36px; height: 36px; border-radius: 50%; display: grid; place-items: center; flex: none;
    color: var(--c); background: color-mix(in srgb, var(--c) 20%, transparent); }
  .title { flex: 1; min-width: 0; }
  .title b { display: block; font-size: 14px; font-weight: 500; line-height: 20px; }
  .title span { font-size: 12px; line-height: 16px; color: var(--secondary-text-color); }
  button { font: inherit; color: inherit; border: 0; cursor: pointer; border-radius: 12px; min-height: 40px;
    padding: 0 12px; background: color-mix(in srgb, var(--primary-text-color) 7%, transparent); }
  button:focus-visible, input:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 1px; }
  button[aria-pressed="true"] { background: color-mix(in srgb, var(--deep-orange-color) 35%, transparent); }
  .days button[aria-pressed="true"] { font-weight: 500;
    background: color-mix(in srgb, var(--primary-color) 45%, transparent); }
  button.main { background: var(--primary-color); color: var(--text-primary-color); }
  button:disabled { opacity: .45; cursor: default; }
  .days, .foot { display: flex; gap: 6px; }
  .days button { flex: 1; padding: 0 4px; font-size: 13px; }
  .bar { position: relative; height: 26px; border-radius: 8px; overflow: hidden;
    background: color-mix(in srgb, var(--primary-text-color) 7%, transparent); }
  .bar i { position: absolute; inset-block: 0; display: grid; place-items: center; font-style: normal;
    font-size: 11px; overflow: hidden; white-space: nowrap; border-inline-end: 1px solid var(--card-background-color); }
  .row { display: grid; grid-template-columns: 24px 1fr auto auto; align-items: center; gap: 8px; min-height: 44px; }
  .row ha-icon { color: var(--secondary-text-color); }
  .row.off .value, .row.off input { opacity: .4; }
  .name { font-size: 14px; }
  .name button { min-height: 28px; font-size: 12px; margin-inline-start: 6px; padding: 0 10px; }
  input { font: inherit; color: inherit; height: 40px; box-sizing: border-box; border: 0; border-radius: 12px;
    padding: 0 8px; background: color-mix(in srgb, var(--primary-text-color) 7%, transparent); color-scheme: light dark; }
  .value { display: flex; align-items: center; justify-content: flex-end; min-width: 132px; }
  .value button { width: 40px; padding: 0; font-size: 20px; }
  .value button.wide { width: 100%; font-size: 14px; }
  .value span { flex: 1; text-align: center; font-variant-numeric: tabular-nums; }
  .foot { justify-content: flex-end; align-items: center; }
  .foot p { flex: 1; margin: 0; font-size: 12px; color: var(--secondary-text-color); }
  .foot p.bad { color: var(--error-color); }
`;

class HiThermostatScheduleCard extends HTMLElement {
  static getStubConfig(hass) {
    const entity = Object.values(hass.entities).find(
      (e) => e.platform === "hi_thermostat" && e.entity_id.startsWith("climate."),
    );
    return { entity: entity?.entity_id ?? "", zone: 1 };
  }

  setConfig(config) {
    if (!config.entity) throw new Error("Choose the thermostat (entity)");
    this._config = { zone: 1, ...config };
    this._data = null;
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this._draw();
  }

  set hass(hass) {
    const before = this._hass;
    this._hass = hass;
    if (!this._data && !this._busy && !this._error) this._load();
    else if (this._modeOf(before) !== this._modeOf(hass)) this._draw();
  }

  getCardSize() {
    return 6;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 9 };
  }

  _modeOf(hass) {
    if (!hass) return "";
    const climate = hass.states[this._config.entity]?.state;
    if (!climate || climate === "unavailable") return "No answer from the thermostat";
    let follows = climate === "auto";
    if (Number(this._config.zone) === 2) {
      const device = hass.entities[this._config.entity]?.device_id;
      const mode = Object.values(hass.entities).find(
        (e) => e.device_id === device && e.translation_key === "zone_2_mode",
      );
      follows = hass.states[mode?.entity_id]?.state === "schedule";
    }
    if (climate === "off") return follows ? "Ready, but the thermostat is off" : "Not in use: thermostat is off";
    return follows ? "Running" : "Not in use: set to manual";
  }

  _call(service, data, response) {
    const device_id = this._hass.entities[this._config.entity]?.device_id;
    const zone = Number(this._config.zone);
    return this._hass.callService(
      "hi_thermostat", service, { device_id, zone, ...data }, undefined, false, response,
    );
  }

  async _run(note, action) {
    this._busy = true;
    this._error = "";
    this._note = note;
    this._draw();
    try {
      await action();
    } catch (err) {
      this._error = err?.message || String(err);
    }
    this._busy = false;
    this._draw();
  }

  _load() {
    return this._run("Reading the thermostat…", async () => {
      this._data = (await this._call("get_schedule", {}, true)).response;
      const today = WEEK[(new Date().getDay() + 6) % 7];
      const groups = GROUPS[this._data.layout];
      this._choose(this._days ?? groups.find((g) => g.includes(today)));
      this._note = "";
    });
  }

  _choose(days) {
    this._days = days;
    this._periods = copy(this._data.days[days[0]]);
    // Only the weekend can leave periods out, so drop that from a mixed choice
    if (days.some((d) => !["sat", "sun"].includes(d))) this._periods.forEach((p) => delete p.enabled);
  }

  _changed() {
    return this._days.some(
      (day) => JSON.stringify(this._plain(this._data.days[day])) !== JSON.stringify(this._plain(this._periods)),
    );
  }

  _plain(periods) {
    return periods.map(({ enabled = true, ...rest }) => ({ ...rest, enabled }));
  }

  _save() {
    return this._run("Saving. This can take up to a minute…", async () => {
      await this._call("set_schedule", { days: this._days, periods: this._periods });
      this._data = (await this._call("get_schedule", {}, true)).response;
      this._choose(this._days);
      this._note = "Saved on the thermostat";
    });
  }

  _toggleDays(group) {
    this._note = "";
    if (this._data.layout === "five_two") return this._choose(group);
    // Every day separately: tap several days to give them the same times
    const has = this._days.includes(group[0]);
    const days = has ? this._days.filter((d) => d !== group[0]) : [...this._days, group[0]];
    if (!days.length) return;
    if (this._days.length === 1 && has) return;
    const keep = this._periods;
    this._days = WEEK.filter((d) => days.includes(d));
    this._periods = keep;
    if (this._days.some((d) => !["sat", "sun"].includes(d))) this._periods.forEach((p) => delete p.enabled);
  }

  _draw() {
    if (!this.shadowRoot) return;
    const el = (tag, props = {}, ...children) => {
      const node = document.createElement(tag);
      const { style, aria, ...rest } = props;
      Object.assign(node, rest);
      if (style) node.style.cssText = style;
      for (const [key, value] of Object.entries(aria ?? {})) node.setAttribute(`aria-${key}`, value);
      node.append(...children.filter((c) => c !== null && c !== undefined));
      return node;
    };
    const icon = (name) => {
      const node = document.createElement("ha-icon");
      node.setAttribute("icon", name);
      return node;
    };
    const redo = (fn) => () => {
      fn();
      this._draw();
    };
    const two = Number(this._config.zone) === 2;
    const mode = this._modeOf(this._hass);
    const name = this._config.name ?? this._hass?.states[this._config.entity]?.attributes.friendly_name ?? "";
    const card = el("ha-card", {
      style: `--c: var(--${mode === "Running" ? "deep-orange" : "blue-grey"}-color)`,
    });
    card.append(
      el("div", { className: "head" },
        el("div", { className: "shape" }, icon(this._config.icon ?? (two ? "mdi:radiator" : "mdi:heating-coil"))),
        el("div", { className: "title" }, el("b", { textContent: name }), el("span", { textContent: mode }))),
    );

    if (this._data && !this._open && !this._error) {
      // Closed: just the day at a glance
      card.append(this._bar(el, two));
      card.firstChild.append(el("button", { textContent: "Edit", aria: { expanded: false, label: `Edit ${name}` },
        onclick: redo(() => { this._open = true; }) }));
      this.shadowRoot.replaceChildren(el("style", { textContent: STYLE }), card);
      return;
    }

    if (this._data) {
      card.firstChild.append(el("button", { textContent: "Done", disabled: this._busy, aria: { expanded: true },
        onclick: redo(() => { this._open = this._note = this._error = ""; this._choose(this._days); }) }));
      const groups = GROUPS[this._data.layout];
      card.append(el("div", { className: "days" }, ...groups.map((group) =>
        el("button", {
          textContent: group.length > 1 ? `${LABEL[group[0]]} – ${LABEL[group.at(-1)]}` : LABEL[group[0]],
          disabled: this._busy,
          aria: { pressed: group.every((d) => this._days.includes(d)) },
          onclick: redo(() => this._toggleDays(group)),
        }))));
      card.append(this._bar(el, two));
      this._periods.forEach((period, index) => card.append(this._row(el, icon, redo, period, index, two)));
    }

    const changed = this._data && this._changed();
    const ordered = !this._data || this._periods.every((p, i, all) => !i || minutes(all[i - 1].time) < minutes(p.time));
    const problem = this._error || (ordered ? "" : "Each time must be later than the one above");
    card.append(el("div", { className: "foot" },
      el("p", { className: problem ? "bad" : "", textContent: problem || this._note || "", role: "status" }),
      this._data
        ? el("button", { textContent: "Undo", disabled: this._busy || !changed,
            onclick: redo(() => { this._error = ""; this._choose(this._days); }) })
        : el("button", { textContent: "Try again", hidden: !this._error, onclick: () => this._load() }),
      this._data ? el("button", { className: "main", textContent: "Save", disabled: this._busy || !changed || !ordered,
        onclick: () => this._save() }) : null));
    this.shadowRoot.replaceChildren(el("style", { textContent: STYLE }), card);
  }

  _bar(el, two) {
    const steps = this._periods.filter((p) => p.enabled !== false);
    const day = 1440;
    // Before the first step the last one of the day before still applies
    const parts = [{ ...steps.at(-1), time: "00:00" }, ...steps];
    const heat = (p) => (two ? (p.on ? 1 : 0) : Math.max(0, Math.min(1, (p.temperature - 10) / 18)));
    return el("div", { className: "bar", aria: { hidden: "true" } }, ...parts.map((p, i) => {
      const from = minutes(p.time);
      const to = i + 1 < parts.length ? minutes(parts[i + 1].time) : day;
      return el("i", {
        textContent: two ? (p.on ? "On" : "") : `${p.temperature}°`,
        style: `left:${(from / day) * 100}%;width:${(Math.max(0, to - from) / day) * 100}%;` +
          `background:color-mix(in srgb, var(--deep-orange-color) ${Math.round(heat(p) * 60)}%, transparent)`,
      });
    }));
  }

  _row(el, icon, redo, period, index, two) {
    const [label, symbol] = PERIODS[period.period] ?? [`Period ${index + 1}`, "mdi:clock-outline"];
    const off = period.enabled === false;
    const locked = this._busy || off;
    const step = (by) => redo(() => {
      this._note = "";
      const next = period.temperature + by;
      period.temperature = Math.max(this._data.minimum, Math.min(this._data.maximum, next));
    });
    const value = two
      ? [el("button", { className: "wide", textContent: period.on ? "On" : "Off", disabled: locked,
          aria: { pressed: period.on, label: `${label}: ${period.on ? "on" : "off"}` },
          onclick: redo(() => { this._note = ""; period.on = !period.on; }) })]
      : [el("button", { textContent: "−", disabled: locked, aria: { label: `${label}: cooler` }, onclick: step(-0.5) }),
        el("span", { textContent: `${period.temperature.toFixed(1)}°` }),
        el("button", { textContent: "+", disabled: locked, aria: { label: `${label}: warmer` }, onclick: step(0.5) })];
    return el("div", { className: off ? "row off" : "row" },
      icon(symbol),
      el("div", { className: "name" }, label,
        "enabled" in period
          ? el("button", { textContent: off ? "Skipped" : "Skip", disabled: this._busy, aria: { pressed: off },
              onclick: redo(() => { period.enabled = off; }) })
          : null),
      el("input", { type: "time", value: period.time, disabled: locked, aria: { label: `${label} time` },
        onchange: (event) => {
          if (event.target.value) period.time = event.target.value.slice(0, 5);
          this._note = "";
          this._draw();
        } }),
      el("div", { className: "value" }, ...value));
  }
}

if (!customElements.get("hi-thermostat-schedule-card")) {
  customElements.define("hi-thermostat-schedule-card", HiThermostatScheduleCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "hi-thermostat-schedule-card",
    name: "Hi Thermostat schedule",
    description: "Edit the weekly schedule kept in the thermostat",
  });
}
