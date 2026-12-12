import { writeFile } from "node:fs/promises";
import { pathToFileURL } from "node:url";

const STATION = "47927";
const MAX_AGE_MS = 2 * 60 * 60 * 1000;

function describeWeather(code, cloud) {
  if (code === 10) return { icon: "🌫️", text: "もや" };
  if (code >= 30 && code <= 35) return { icon: "🌫️", text: "霧" };
  if (code >= 50 && code <= 53) return { icon: "🌧️", text: "霧雨" };
  if (code >= 61 && code <= 63) return { icon: "🌧️", text: "雨" };
  if ([70, 71, 72, 73].includes(code)) return { icon: "🌨️", text: "雪" };
  if (code !== null && (code < 0 || code > 3) && (code < 20 || code > 25)) return null;
  if (cloud === null || cloud > 8) return null;
  if (cloud <= 1) return { icon: "☀️", text: "快晴" };
  if (cloud <= 6) return { icon: "🌤️", text: "晴れ" };
  return { icon: "☁️", text: "曇り" };
}

export function parseLatestObservation(csv, now) {
  let latest = null;
  for (const line of csv.split(/\r?\n/)) {
    const match = line.match(/^47927,(\d{4}),(\d{2}),(\d{2}),(\d{2}),(\d{2}),(AAXX\s+.+)$/);
    if (!match) continue;
    const [, year, month, day, hour, minute, message] = match;
    const stamp = year + "-" + month + "-" + day + "T" + hour + ":" + minute + ":00Z";
    const timestamp = Date.parse(stamp);
    if (!Number.isFinite(timestamp) || timestamp > now || now - timestamp >= MAX_AGE_MS) continue;
    if (latest && latest.timestamp > timestamp) continue;
    const groups = message.replace(/=+$/, "").trim().split(/\s+/);
    if (groups[2] !== STATION || !/^\d{5}$/.test(groups[1]) || groups[1].slice(0,4) !== day + hour) continue;
    const [, , , indicators, wind, ...data] = groups;
    // iX=7 uses automatic present-weather table 4680. iX=5 omits the group.
    const ix = indicators?.[1];
    const boundary = data.findIndex(group => /^(?:222|333|444|555)/.test(group));
    const section = boundary < 0 ? data : data.slice(0, boundary);
    const code = section.find(group => /^7\d{2}[\d/]{2}$/.test(group));
    const cloud = /^[0-8][\d/]{4}$/.test(wind ?? "") ? Number(wind[0]) : null;
    const weather = ix === "7" && code ? describeWeather(Number(code.slice(1,3)), cloud)
      : ix === "5" ? describeWeather(null, cloud) : null;
    latest = { timestamp, stamp, weather };
  }
  return latest?.weather ? { station: STATION, observedAt: latest.stamp, ...latest.weather } : null;
}

const AIRPORTS = { ROMY: "93042", RORS: "93012" };

export function parseAirportWeather(reports, now) {
  const observations = {};
  for (const report of reports) {
    const station = AIRPORTS[report.icaoId];
    const timestamp = Number(report.obsTime) * 1000;
    if (!station || !Number.isFinite(timestamp) || timestamp > now || now - timestamp >= MAX_AGE_MS) continue;
    if (timestamp <= Date.parse(observations[station]?.observedAt)) continue;
    const code = report.wxString ?? "";
    const cloud = report.clouds?.map(layer => layer.cover) ?? [];
    let weather;
    if (/TS/.test(code)) weather = { icon: "⛈️", text: "雷雨または雷" };
    else if (/RA|DZ/.test(code)) weather = { icon: "🌧️", text: "雨" };
    else if (/SN/.test(code)) weather = { icon: "🌨️", text: "雪" };
    else if (/FG|BR/.test(code)) weather = { icon: "🌫️", text: "霧・もや" };
    else if (!code || code === "NSW") {
      if (cloud.some(layer => ["BKN", "OVC"].includes(layer))) weather = { icon: "☁️", text: "曇り" };
      else if (cloud.some(layer => ["FEW", "SCT"].includes(layer))) weather = { icon: "🌤️", text: "晴れ" };
      else if (cloud.some(layer => ["CLR", "SKC", "NSC", "NCD"].includes(layer)) || /\bCAVOK\b/.test(report.rawOb ?? "")) {
        weather = { icon: "🌤️", text: "目立つ雲なし" };
      }
    }
    observations[station] = { station, observedAt: new Date(timestamp).toISOString(), ...weather };
  }
  return observations;
}

async function fetchAirportWeather(now) {
  const response = await fetch("https://aviationweather.gov/api/data/metar?ids=ROMY,RORS&format=json&hours=3", {
    signal: AbortSignal.timeout(12000)
  });
  if (response.status === 204) return {};
  if (!response.ok) throw new Error("METAR HTTP " + response.status);
  return parseAirportWeather(await response.json(), now);
}

async function update() {
  const now = Date.now();
  const format = time => new Date(time).toISOString().slice(0, 16).replace(/\D/g, "");
  const query = new URLSearchParams({ block: STATION, begin: format(now - 4 * 3600000), end: format(now) });
  let observation = null;
  const airports = fetchAirportWeather(now).catch(error => {
    console.warn("Airport observations unavailable:", error.message);
    return {};
  });
  try {
    const response = await fetch("https://www.ogimet.com/cgi-bin/getsynop?" + query, { signal: AbortSignal.timeout(12000) });
    if (!response.ok) throw new Error("HTTP " + response.status);
    observation = parseLatestObservation(await response.text(), now);
  } catch (error) {
    console.warn("Miyakojima SYNOP unavailable:", error.message);
  }
  const destination = new URL("../current-weather.json", import.meta.url);
  await writeFile(destination, JSON.stringify({ observation, airports: await airports }) + "\n");
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) await update();
