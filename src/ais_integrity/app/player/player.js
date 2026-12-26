// Plays back one simulation. Python has already tested every report: this file only draws the
// answers, in order. It never works out a speed or decides about a flag.

const RATES = [1, 2, 4];
const SECONDS_PER_SECOND = 40; // at 1x, 40 simulated seconds pass in one real second
const HOLD = { flagged: 1.8, "not judged": 1.8, first: 0.14, passes: 0.14 }; // seconds to pause
const VIEW = { x: -0.7, y: 0.7, width: 11.4, height: 9.8 }; // nautical miles that must fit
const PLACES = [["San Francisco", -1.3, -2.6], ["Oakland", 4.2, -1.95], ["Sausalito", -4.1, 2.3],
  ["Angel Island", -0.95, 2.5], ["Richmond", 2.6, 6.3]];
const MAP_WIDTH = 21600; // nautical miles around the equator: 360 degrees of 60 minutes
const PLAY = '<svg viewBox="0 0 20 20"><path d="M5.500 3v14L17 10z"/></svg>';
const PAUSE = '<svg viewBox="0 0 20 20"><path d="M4.500 3.500h4v13h-4zM11.500 3.500h4v13h-4z"/></svg>';
const AGAIN = '<svg viewBox="0 0 20 20"><path d="M10 4V1L5 5l5 4V6a5 5 0 1 1-5 5H3a7 7 0 1 0 7-7z"/></svg>';

let background = "simple"; // kept while the reader moves between simulations and pages

// Streamlit calls the default function again after every change in Python. One player is kept for
// each place on the page, so that the chosen playback speed survives.
const players = new WeakMap();

export default function ({ data, parentElement, setStateValue }) {
  let player = players.get(parentElement);
  if (!player) players.set(parentElement, player = createPlayer(parentElement));
  player.choose = (scenario, limit) => setStateValue("choice", { scenario, limit });
  player.show(data);
  return () => { player.remove(); players.delete(parentElement); };
}

function createPlayer(root) {
  const $ = id => root.getElementById ? root.getElementById(id) : root.querySelector("#" + id);
  const map = $("map");
  let data, step = 0, time = 0, playing = false, finished = false, chosen = null;
  let rate = 1, hold = 0, last = 0, width = 0, height = 0, labels = {};

  // --- From nautical miles to pixels ---------------------------------------------------------
  const unit = () => Math.min(width / VIEW.width, height / VIEW.height);
  const X = x => width / 2 + (x - VIEW.x) * unit();
  const Y = y => height / 2 - (y - VIEW.y) * unit();
  const place = p => [X(p.x), Y(p.y)];

  const clock = seconds => new Date(data.start + seconds * 1000).toISOString().slice(11, 19);
  const ship = ref => data.ships.find(s => s.ref === ref);

  // Where a ship really is, between two points of the track that Python sent.
  function position(s, seconds) {
    const n = Math.min(seconds / data.track_every, s.track.length - 1), i = Math.floor(n);
    const a = s.track[i], b = s.track[Math.min(i + 1, s.track.length - 1)];
    return { x: a[0] + (b[0] - a[0]) * (n - i), y: a[1] + (b[1] - a[1]) * (n - i), heading: a[2] };
  }

  // --- Drawing --------------------------------------------------------------------------------
  const ring = (p, radius, color, fill) =>
    `<circle cx="${p[0]}" cy="${p[1]}" r="${radius}" fill="${fill}" stroke="${color}" stroke-width="2.5"/>`;

  function drawCoast() {
    const land = data.land.map(rings => rings.map(points =>
      "M" + points.map(p => `${X(p[0]).toFixed(1)} ${Y(p[1]).toFixed(1)}`).join("L") + "Z").join("")).join("");
    $("coast").innerHTML = `<path d="${land}" fill="var(--land)" fill-rule="evenodd"/>`;
  }

  // Lay the square tiles of a public map under the ships. Every corner goes through the same
  // latitude and longitude as the ships, so both fit. A tile that fails leaves the coast visible.
  function drawTiles() {
    const chosenMap = data.backgrounds.find(b => b.key === background), { url, zoom, less } = chosenMap;
    const [latitude, longitude] = data.middle, shrink = Math.cos(latitude * Math.PI / 180);
    map.className = background;
    $("credit").textContent = "Made-up ships, " + chosenMap.credit;
    $("backgrounds").innerHTML = data.backgrounds.map(b =>
      `<button data-key="${b.key}" aria-pressed="${b.key === background}">${b.name}</button>`).join("");
    $("tiles").replaceChildren();
    if (!url || !width) return;
    const count = 2 ** zoom;
    const column = x => (longitude + x / 60 / shrink + 180) * 60 / MAP_WIDTH * count;
    const row = y => (1 - Math.asinh(Math.tan((latitude + y / 60) * Math.PI / 180)) / Math.PI) / 2 * count;
    const left = i => Math.round(X((i / count * 360 - 180 - longitude) * 60 * shrink));
    const top = j => Math.round(Y((Math.atan(Math.sinh(Math.PI * (1 - 2 * j / count))) * 180 / Math.PI - latitude) * 60));
    const across = width / unit() / 2, down = height / unit() / 2;
    const failed = () => {
      map.className = "simple"; // its colors stay readable without the photo or the chart
      $("credit").textContent = "Some of this map didn't load. It needs internet.";
    };
    for (let i = Math.floor(column(VIEW.x - across)); i <= column(VIEW.x + across); i++) {
      for (let j = Math.floor(row(VIEW.y + down)); j <= row(VIEW.y - down); j++) {
        const tile = new Image();
        tile.alt = ""; tile.draggable = false; tile.referrerPolicy = "no-referrer";
        tile.style.cssText = `left:${left(i)}px;top:${top(j)}px;width:${left(i + 1) - left(i)}px;height:${top(j + 1) - top(j)}px`;
        tile.onerror = () => { if (tile.isConnected) { tile.remove(); failed(); } };
        tile.src = `${url}${zoom - less}/${j}/${i}`;
        $("tiles").append(tile);
      }
    }
  }

  function namesAndScale() {
    const names = background === "chart" ? "" : PLACES.map(([name, x, y]) => // a chart has its own
      `<text class="place" x="${X(x)}" y="${Y(y)}" text-anchor="middle">${name}</text>`).join("");
    return names + `<path d="M16 ${height - 16}h${unit() * 2}" stroke="var(--ink)" stroke-width="2"/>`
      + `<text x="16" y="${height - 23}">2 nautical miles</text>`;
  }

  function draw() {
    if (!width || !data) return;
    const tested = data.steps.slice(0, step), now = tested[step - 1], busy = [];
    let lines = "", flags = "", key = "";
    for (const t of tested) {
      const b = place(t), a = t.from && place(t.from);
      if (t.verdict === "flagged") {
        const wide = t === now;
        flags += `<path d="M${a}L${b}" stroke="var(--flag)" stroke-width="${wide ? 4 : 2}"/>`;
        if (!wide) flags += ring(a, 2.5, "var(--flag)", "var(--flag)") + ring(b, 2.5, "var(--flag)", "var(--flag)");
        for (let i = 0; i <= 8; i++) busy.push([a[0] + (b[0] - a[0]) * i / 8, a[1] + (b[1] - a[1]) * i / 8]);
      } else {
        if (a) lines += `<path d="M${a}L${b}" stroke="var(--trail)" stroke-width="2"${t.verdict === "not judged" ? ' stroke-dasharray="2 7"' : ""}/>`;
        lines += `<circle cx="${b[0]}" cy="${b[1]}" r="2" fill="var(--trail)"/>`;
      }
    }
    // The answer key, shown only once the run is over: where the ship really was.
    if (finished && !playing) for (const t of data.steps.filter(t => t.really)) {
      const a = place(t.really), b = place(t);
      busy.push(b);
      key += `<path d="M${a}L${b}" stroke="var(--key, var(--ink))" stroke-dasharray="2 5"/>`
        + `<rect x="${a[0] - 4}" y="${a[1] - 4}" width="8" height="8" fill="#fff" stroke="var(--ink)" stroke-width="1.5"/>`;
    }
    if (now) {
      const flagged = now.verdict === "flagged", color = flagged ? "var(--flag)" : "var(--blue)";
      if (flagged) key += ring(place(now.from), 5, color, "#fff");
      key += ring(place(now), flagged ? 7 : 4, color, "#fff");
    }
    placeLabels(busy);
    $("chart").innerHTML = `${namesAndScale()}<g>${lines}${flags}${key}</g><g id="ships"></g>`;
    drawShips();
    drawPanels(tested, now);
  }

  // Put each ship's name on the side where it covers the least.
  function placeLabels(busy) {
    const spots = data.ships.map(s => place(position(s, time)));
    busy.push(...spots);
    data.ships.forEach((s, i) => {
      const [x, y] = spots[i], wide = s.kind.length * 7, gap = s.size + 8;
      const cost = ([dx, dy, anchor]) => {
        const left = x + dx - (anchor === "middle" ? wide / 2 : anchor === "end" ? wide : 0), top = y + dy - 12;
        const covered = busy.filter(p => p[0] > left - 8 && p[0] < left + wide + 8 && p[1] > top - 8 && p[1] < top + 24);
        const outside = left < 4 || left + wide > width - 4 || top < 40 || top > height - 40;
        return covered.length * 3 + (outside ? 9 : 0);
      };
      const sides = [[0, -gap, "middle"], [0, gap + 10, "middle"], [gap + 4, 5, "start"], [-gap - 4, 5, "end"]];
      labels[s.ref] = sides.reduce((best, side) => cost(side) < cost(best) ? side : best);
      busy.push([x + labels[s.ref][0], y + labels[s.ref][1] - 5]);
    });
  }

  // The ships move on every frame. The rest is only redrawn when a report is tested.
  function drawShips() {
    const now = data.steps[step - 1];
    $("ships").innerHTML = data.ships.map(s => {
      const p = position(s, time), [x, y] = place(p), [dx, dy, anchor] = labels[s.ref], z = s.size;
      const hull = `M0 ${-z}Q${z * .5} ${-z * .4} ${z * .42} ${z * .2}V${z * .8}H${-z * .42}V${z * .2}Q${-z * .5} ${-z * .4} 0 ${-z}Z`;
      const fill = now && now.ship === s.ref ? "var(--blue)" : "var(--ship)";
      return `<path transform="translate(${x} ${y}) rotate(${p.heading})" d="${hull}" fill="${fill}" stroke="var(--sea)" stroke-width="1.5"/>`
        + `<text x="${x + dx}" y="${y + dy}" text-anchor="${anchor}">${s.kind}</text>`;
    }).join("");
    $("clock").textContent = clock(time);
  }

  function drawPanels(tested, now) {
    const count = data.steps.length, atEnd = step === count, revealed = finished && !playing;
    const action = playing ? "Pause" : atEnd ? "Run again" : "Run";
    $("run").innerHTML = playing ? PAUSE : atEnd ? AGAIN : PLAY;
    $("run").setAttribute("aria-label", action);
    $("run").title = action + " (space bar)";
    $("back").disabled = step === 0;
    $("next").disabled = atEnd;
    $("rate").textContent = rate + "×";
    $("seek").max = count;
    $("seek").value = step;
    $("seek").style.setProperty("--part", step / count * 100 + "%");
    $("marks").innerHTML = data.events.filter(e => revealed || e.step < step)
      .map(e => `<i style="left:${(e.step + 1) / count * 100}%"></i>`).join("");

    const summary = revealed && atEnd && chosen === null;
    $("working").className = now && !summary ? now.verdict : "";
    $("working").textContent = summary ? "All reports tested" : now ? `${ship(now.ship).kind}: ${now.working}`
      : "Press play to test each report";

    const latest = Object.fromEntries(tested.map(t => [t.ship, t]));
    for (const s of data.ships) drawSpeed(s, latest[s.ref]);
    drawFindings(revealed);
  }

  // The scale ends at twice the limit, so the limit is always in the middle.
  function drawSpeed(s, t) {
    const lane = $("lane-" + s.ref), value = $("value-" + s.ref), part = knots => Math.min(100, knots / data.limit * 50) + "%";
    const judged = t && t.speed !== null, flagged = t && t.verdict === "flagged";
    lane.className = "lane" + (flagged ? " flagged" : "");
    value.className = "value" + (flagged ? " flagged" : "");
    lane.querySelector("i").style.width = judged ? part(t.speed) : "0";
    lane.querySelector("u").hidden = !t;
    if (t) lane.querySelector("u").style.left = part(t.reported);
    value.textContent = judged ? t.shown + " kn" : t && t.verdict === "not judged" ? "silent" : "–";
  }

  // While playing: what the rule flagged so far. At the end: how that compares with the truth.
  function drawFindings(revealed) {
    const shown = revealed ? data.findings : data.events.filter(e => e.step < step);
    $("found-title").textContent = revealed ? "How the rule did" : `Flags after ${step} of ${data.steps.length} reports`;
    $("totals").hidden = !revealed;
    $("totals").innerHTML = data.totals.map(([count, name]) => `<div><b>${count}</b><span>${name}</span></div>`).join("");
    $("earth").hidden = !revealed; // the file holds the answers
    $("empty").hidden = revealed || shown.length > 0;
    $("empty").textContent = step ? "Nothing flagged so far." : "Flagged reports will be listed here.";
    $("findings").innerHTML = shown.map((f, i) =>
      `<li><button data-item="${i}"${chosen === i ? " aria-current='true'" : ""}><b>${f.title}`
      + (f.result ? `<em class="${f.result === "Caught" ? "" : "wrong"}">${f.result}</em>` : "")
      + `</b><span>${f.detail}</span></button></li>`).join("");
    $("findings").querySelectorAll("button").forEach((button, i) => {
      button.onclick = () => { goTo(shown[i].step + 1, i); if (innerWidth < 900) map.scrollIntoView({ block: "start" }); };
    });
  }

  // --- Playing --------------------------------------------------------------------------------
  function goTo(newStep, item = null) {
    playing = false;
    step = Math.max(0, Math.min(data.steps.length, newStep));
    time = step ? data.steps[step - 1].time : 0;
    chosen = item;
    if (step === data.steps.length) finished = true;
    draw();
  }

  function run() {
    if (playing) playing = false;
    else {
      if (step === data.steps.length) step = time = 0;
      playing = true; finished = false; chosen = null; hold = 0; last = performance.now();
      requestAnimationFrame(frame);
    }
    draw();
  }

  function frame(stamp) {
    if (!playing) return;
    const passed = Math.min(0.1, Math.max(0, stamp - last) / 1000) * rate;
    last = stamp;
    if (!width) { requestAnimationFrame(frame); return; } // not on screen yet
    if (hold > 0) hold -= passed;
    else {
      const next = data.steps[step];
      time += passed * SECONDS_PER_SECOND;
      if (!next) { playing = false; finished = true; draw(); return; }
      if (next.time <= time) { time = next.time; step++; hold = HOLD[next.verdict]; draw(); }
      else drawShips();
    }
    requestAnimationFrame(frame);
  }

  // --- Setting up -----------------------------------------------------------------------------
  function show(newData) {
    const changed = !data || data.scenario !== newData.scenario || data.limit !== newData.limit;
    data = newData;
    if (!changed && !data.play) return;
    step = time = 0; playing = finished = false; chosen = null; labels = {};

    const groups = [...new Set(data.menu.map(s => s.group))], of = g => data.menu.filter(s => s.group === g);
    $("pick").innerHTML = groups.map(g => `<optgroup label="${g}">` + of(g).map(s =>
      `<option value="${s.key}">${s.name}</option>`).join("") + "</optgroup>").join("");
    $("pick").value = data.scenario;
    $("list").innerHTML = groups.map(g => `<h3>${g}</h3>` + of(g).map(s =>
      `<button data-key="${s.key}" title="${s.about}"${s.key === data.scenario ? ' aria-current="true"' : ""}>${s.name}</button>`).join("")).join("");
    $("list").querySelectorAll("button").forEach(b => { b.onclick = () => player.choose(b.dataset.key, data.limit); });
    $("about").textContent = data.menu.find(s => s.key === data.scenario).about;
    $("knots").textContent = data.limit + " knots";
    $("less").disabled = data.limit <= data.limits[0];
    $("more").disabled = data.limit >= data.limits[1];
    $("limit-note").textContent = data.limit_note;
    $("speeds").innerHTML = data.ships.map(s => `<span>${s.kind}</span><div class="lane" id="lane-${s.ref}"><i></i><u></u><s></s></div>`
      + `<span class="value" id="value-${s.ref}"></span>`).join("") + `<span></span><span class="axis">limit ${data.limit} knots</span><span></span>`;
    drawCoast();
    drawTiles();
    draw();
    if (data.play) run();
  }

  $("run").onclick = run;
  $("back").onclick = () => goTo(step - 1);
  $("next").onclick = () => goTo(step + 1);
  $("seek").oninput = e => goTo(+e.target.value);
  $("rate").onclick = () => { rate = RATES[(RATES.indexOf(rate) + 1) % RATES.length]; draw(); };
  $("pick").onchange = e => player.choose(e.target.value, data.limit);
  $("backgrounds").onclick = e => {
    const key = e.target.closest("button")?.dataset.key;
    if (!key || key === background) return;
    background = key;
    drawTiles();
    draw();
    $("backgrounds").querySelector("[aria-pressed=true]").focus({ preventScroll: true });
  };
  $("earth").onclick = () => {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([data.earth.text], { type: "application/vnd.google-earth.kml+xml" }));
    link.download = data.earth.name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 60000);
  };
  $("less").onclick = () => player.choose(data.scenario, Math.max(data.limits[0], data.limit - 5));
  $("more").onclick = () => player.choose(data.scenario, Math.min(data.limits[1], data.limit + 5));

  function onKey(e) {
    const target = e.composedPath()[0], typing = target.closest?.("input, select, textarea, [contenteditable]");
    if (e.ctrlKey || e.metaKey || e.altKey || typing) return;
    // The space bar presses whichever button has the focus, so leave that alone.
    if (e.key === " " && !target.closest?.("button, a")) { e.preventDefault(); run(); }
    if (e.key === "ArrowRight") { e.preventDefault(); goTo(step + 1); }
    if (e.key === "ArrowLeft") { e.preventDefault(); goTo(step - 1); }
  }
  document.addEventListener("keydown", onKey);
  // A mouse click gives up the focus, so that the space bar means run or pause after it.
  root.addEventListener("click", e => { if (e.detail) e.target.closest?.("button")?.blur(); });
  const resized = new ResizeObserver(() => { width = map.clientWidth; height = map.clientHeight; if (data && width) { drawCoast(); drawTiles(); draw(); } });
  resized.observe(map);

  const player = {
    show,
    remove() { playing = false; resized.disconnect(); document.removeEventListener("keydown", onKey); },
  };
  return player;
}
