// Plays back one simulation. Python has already tested every report: this file only draws the
// answers, in order. It never works out a speed or decides about a flag.

const RATES = [1, 2, 4];
const HOLD = { flagged: 1.8, "not judged": 1.8, first: 0.14, passes: 0.14 }; // seconds to pause
const PLACES = [["San Francisco", -1.3, -2.6], ["Oakland", 4.2, -1.95], ["Sausalito", -4.1, 2.3],
  ["Angel Island", -0.95, 2.5], ["Richmond", 2.6, 6.3]];
const DOT = 4, DOT_GAP = 8, CARD = [252, 164]; // pixels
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
  player.choose = (scenario, limit, fake = null) => setStateValue("choice", { scenario, limit, fake, at: Date.now() }); // `at`: never equal, so always sent
  player.show(data);
  return () => { player.remove(); players.delete(parentElement); };
}

function createPlayer(root) {
  const $ = id => root.getElementById ? root.getElementById(id) : root.querySelector("#" + id);
  const map = $("map");
  let data, step = 0, time = 0, playing = false, finished = false, chosen = null;
  let rate = 1, hold = 0, last = 0, width = 0, height = 0, labels = {};
  let selected = null, drag = null, sending = 0; // the report being moved: { ref, x, y }

  // --- From nautical miles to pixels ---------------------------------------------------------
  const unit = () => Math.min(width / data.view.width, height / data.view.height);
  const X = x => width / 2 + (x - data.view.x) * unit();
  const Y = y => height / 2 - (y - data.view.y) * unit();
  const spot = event => { // the reverse, for a click or a touch
    const box = map.getBoundingClientRect();
    return { x: data.view.x + (event.clientX - box.left - width / 2) / unit(), y: data.view.y - (event.clientY - box.top - height / 2) / unit() };
  };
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

  const halo = (p, radius, color) => `<circle cx="${p[0]}" cy="${p[1]}" r="${radius}" fill="${color}" opacity=".25"/>`;

  function drawCoast() {
    const land = data.land.map(rings => rings.map(points =>
      "M" + points.map(p => `${X(p[0]).toFixed(1)} ${Y(p[1]).toFixed(1)}`).join("L") + "Z").join("")).join("");
    // Land is a grid of small squares: one wherever the middle of the square is on land.
    const shape = new Path2D(land), pen = document.createElement("canvas").getContext("2d");
    let dots = "";
    for (let y = DOT_GAP / 2; y < height; y += DOT_GAP) for (let x = DOT_GAP / 2; x < width; x += DOT_GAP)
      if (pen.isPointInPath(shape, x, y, "evenodd")) dots += `M${x - DOT / 2} ${y - DOT / 2}h${DOT}v${DOT}h-${DOT}z`;
    // The same squares again, brighter, seen only through a soft light around the ship being tested.
    $("coast").innerHTML = `<defs><radialGradient id="glow"><stop stop-color="#fff"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient>`
      + `<mask id="lit" maskUnits="userSpaceOnUse" x="0" y="0" width="${width}" height="${height}"><circle id="light" r="190" fill="url(#glow)"/></mask></defs>`
      + `<path d="${land}" fill="none" stroke="var(--shore)"/><path class="dots" d="${dots}"/><path class="dots near" d="${dots}" mask="url(#lit)"/>`;
  }

  // Lay the square tiles of a public map under the ships. Every corner goes through the same
  // latitude and longitude as the ships, so both fit. A tile that fails leaves the coast visible.
  function drawTiles() {
    const chosenMap = data.backgrounds.find(b => b.key === background), { url, sharper, most, less } = chosenMap;
    const [latitude, longitude] = data.middle, shrink = Math.cos(latitude * Math.PI / 180);
    map.className = background;
    const credit = data.who + ", " + chosenMap.credit;
    $("credit").textContent = url ? credit + ". Loading" : credit;
    $("backgrounds").innerHTML = data.backgrounds.map(b =>
      `<button data-key="${b.key}" aria-pressed="${b.key === background}">${b.name}</button>`).join("");
    $("tiles").replaceChildren();
    if (!url || !width) return;
    // The first zoom at which one pixel of the map is no larger than one pixel of the page.
    const zoom = Math.min(most, sharper + Math.ceil(Math.log2(unit() * MAP_WIDTH * shrink / 256)));
    const count = 2 ** zoom;
    const column = x => (longitude + x / 60 / shrink + 180) * 60 / MAP_WIDTH * count;
    const row = y => (1 - Math.asinh(Math.tan((latitude + y / 60) * Math.PI / 180)) / Math.PI) / 2 * count;
    const left = i => Math.round(X((i / count * 360 - 180 - longitude) * 60 * shrink));
    const top = j => Math.round(Y((Math.atan(Math.sinh(Math.PI * (1 - 2 * j / count))) * 180 / Math.PI - latitude) * 60));
    const across = width / unit() / 2, down = height / unit() / 2;
    let loaded = 0;
    const failed = () => {
      map.className = "simple"; // its colors stay readable without the photo or the chart
      $("credit").textContent = "Some of this map didn't load. It needs internet.";
    };
    for (let i = Math.floor(column(data.view.x - across)); i <= column(data.view.x + across); i++) {
      for (let j = Math.floor(row(data.view.y + down)); j <= row(data.view.y - down); j++) {
        const tile = new Image();
        tile.alt = ""; tile.draggable = false; tile.referrerPolicy = "no-referrer";
        tile.style.cssText = `left:${left(i)}px;top:${top(j)}px;width:${left(i + 1) - left(i)}px;height:${top(j + 1) - top(j)}px`;
        tile.onload = () => { // the simple coast stays until every tile is there
          if (!tile.isConnected || ++loaded < $("tiles").children.length) return;
          map.classList.add("loaded");
          $("credit").textContent = credit;
        };
        tile.onerror = () => { if (tile.isConnected) { tile.remove(); failed(); } };
        tile.src = `${url}${zoom - less}/${j}/${i}`;
        $("tiles").append(tile);
      }
    }
  }

  function namesAndScale() {
    const names = background === "chart" ? "" : PLACES.filter(([name, x]) => // a chart has its own names
      X(x) > name.length * 3.5 && X(x) < width - name.length * 3.5).map(([name, x, y]) =>
      `<text class="place" x="${X(x)}" y="${Y(y)}" text-anchor="middle">${name}</text>`).join("");
    const scale = [5, 2, 1, 0.5, 0.2, 0.1, 0.05].find(miles => miles * unit() < 170) || 0.05;
    return names + `<path d="M16 ${height - 16}h${unit() * scale}" stroke="var(--ink)" stroke-width="2"/>`
      + `<text x="16" y="${height - 23}">${scale} nautical mile${scale === 1 ? "" : "s"}</text>`;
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
        lines += `<circle cx="${b[0]}" cy="${b[1]}" r="2.5" fill="var(--trail)"/>`;
      }
    }
    // The answer key, shown only once the run is over: where the ship really was.
    if (finished && !playing) for (const t of data.steps.filter(t => t.really)) {
      const a = place(t.really), b = place(t);
      busy.push(b);
      key += `<path d="M${a}L${b}" stroke="var(--key, var(--ink))" stroke-dasharray="2 5"/>`
        + `<rect x="${a[0] - 4}" y="${a[1] - 4}" width="8" height="8" fill="#fff" stroke="var(--ink)" stroke-width="1.5"/>`;
    }
    if (drag) {
      const a = place(data.own.reports[drag.ref]), b = place(drag);
      busy.push(b);
      key += `<path d="M${a}L${b}" stroke="var(--key, var(--ink))" stroke-dasharray="2 5"/>` + ring(b, 7, "var(--accent)", "#fff");
    } else if (now) {
      const flagged = now.verdict === "flagged", color = flagged ? "var(--flag)" : "var(--accent)";
      if (flagged) key += ring(place(now.from), 5, color, "#fff") + halo(place(now), 17, color);
      $("light").setAttribute("transform", `translate(${place(now)})`);
      key += ring(place(now), flagged ? 7 : 4, color, "#fff");
    }
    placeLabels(busy);
    drawCard(now);
    $("chart").innerHTML = `${namesAndScale()}<g>${lines}${flags}${key}</g><g id="ships"></g>`;
    drawShips();
    drawPanels(tested, now);
    drawHandles();
  }

  // Put each ship's name on the side where it covers the least.
  function placeLabels(busy) {
    const spots = data.ships.map(s => place(position(s, time)));
    busy.push(...spots);
    data.ships.forEach((s, i) => {
      const [x, y] = spots[i], wide = s.kind.length * 7, gap = data.own ? 30 : s.size + 8; // clear of the handle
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
      const active = now && now.ship === s.ref;
      const fill = !active ? "var(--ship)" : now.verdict === "flagged" ? "var(--flag)" : "var(--accent)";
      return (active ? halo([x, y], z * 1.7, fill) : "") + `<path transform="translate(${x} ${y}) rotate(${p.heading})" d="${hull}" fill="${fill}" stroke="var(--sea)" stroke-width="1.5"/>`
        + `<text x="${x + dx}" y="${y + dy}" text-anchor="${anchor}">${s.kind}</text>`;
    }).join("");
    $("clock").textContent = clock(time);
  }

  function drawHandles() {
    $("handles").hidden = !data.own || playing;
    if (!data.own || playing) return;
    for (const handle of $("handles").children) {
      const [x, y] = place(handleSpot(handle.dataset.ship));
      handle.style.left = x + "px";
      handle.style.top = y + "px";
      handle.setAttribute("aria-pressed", handle.dataset.ship === (drag ? drag.ref : selected));
    }
  }

  // A ship's handle is on the ship, or on its moved report once that is on the map.
  function handleSpot(ref) {
    if (drag && drag.ref === ref) return drag;
    const report = data.own.reports[ref].step;
    return data.own.moved === ref && step > report ? data.steps[report] : position(ship(ref), time);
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
    drawBars(revealed ? count : step);

    const hint = data.own && !data.own.moved && !playing && !revealed;
    const summary = revealed && atEnd && chosen === null;
    $("working").className = now && !summary ? now.verdict : "";
    // On a phone, the results are below the screen, so say it here too.
    const verdict = data.own?.moved && revealed && chosen === 0 ? data.findings[0].result + ". " : "";
    if (drag || hint) $("working").className = "";
    $("working").textContent = drag ? movedBy() : hint ? selected ? `${ship(selected).kind}: click where its report should be` : "Drag a ship to fake its position" : summary ? "All reports tested" : now ? `${verdict}${ship(now.ship).kind}: ${now.working}`
      : "Press play to test each report";

    const latest = Object.fromEntries(tested.map(t => [t.ship, t]));
    for (const s of data.ships) {
      drawSpeed(s, latest[s.ref]);
      $("dot-" + s.ref).classList.toggle("flagged", tested.some(t => t.ship === s.ref && t.verdict === "flagged"));
    }
    drawFindings(revealed);
  }

  // Behind the playback slider: one bar for each report, as high as the speed it needed. The limit
  // is halfway up. Reports that were not tested yet stay low, so that nothing is given away.
  function drawBars(known) {
    const count = data.steps.length;
    $("marks").innerHTML = `<svg preserveAspectRatio="none" viewBox="0 0 ${count} 100">` + data.steps.map((t, i) => {
      const judged = i < known && t.speed !== null, high = judged ? Math.max(4, Math.min(100, t.speed / data.limit * 50)) : 3;
      const color = !judged ? "var(--edge)" : t.verdict === "flagged" ? "var(--flag)" : "var(--accent)";
      return `<rect x="${i + 0.2}" y="${100 - high}" width=".6" height="${high}" fill="${color}"${i < step ? "" : ' opacity=".4"'}/>`;
    }).join("") + `<path class="limit" d="M0 50H${count}"/><path class="now" d="M${step} 0V100"/></svg>`;
  }

  // The evidence for a flag, on the spot nearby where it covers the least.
  function drawCard(now) {
    const card = $("card"), [wide, tall] = CARD;
    card.hidden = !now || now.verdict !== "flagged" || Boolean(drag) || width < 600 || (finished && !playing && chosen === null);
    if (card.hidden) return;
    card.innerHTML = `<h2>${ship(now.ship).kind}<em>Flagged</em></h2><dl>`
      + [["Speed needed", now.shown + " knots"], ["Limit", data.limit + " knots"], ["Distance", now.distance], ["Time between", now.gap]]
        .map(([name, value]) => `<div><dt>${name}</dt><dd>${value}</dd></div>`).join("") + "</dl>";
    const a = place(now.from), b = place(now), keep = [];
    for (let i = 0; i <= 12; i++) keep.push([a[0] + (b[0] - a[0]) * i / 12, a[1] + (b[1] - a[1]) * i / 12]);
    for (const s of data.ships) { // each ship and its name
      const [x, y] = place(position(s, time)), [dx, dy, anchor] = labels[s.ref], long = s.kind.length * 8;
      const left = x + dx - (anchor === "middle" ? long / 2 : anchor === "end" ? long : 0);
      for (const point of [[x, y], [left, y + dy], [left + long / 2, y + dy], [left + long, y + dy]]) keep.push(point, point);
    }
    let best = null;
    for (let top = 60; top <= height - tall - 60; top += 20) for (let left = 12; left <= width - wide - 12; left += 20) {
      const covered = keep.filter(([x, y]) => x > left - 24 && x < left + wide + 24 && y > top - 20 && y < top + tall + 20).length;
      const cost = covered * 1000 + Math.hypot(left + wide / 2 - b[0], top + tall / 2 - b[1]);
      if (!best || cost < best.cost) best = { cost, left, top };
    }
    card.hidden = !best;
    if (best) { card.style.left = best.left + "px"; card.style.top = best.top + "px"; }
  }

  // The scale ends at twice the limit, so the limit is always in the middle.
  function drawSpeed(s, t) {
    const lane = $("lane-" + s.ref), value = $("value-" + s.ref), part = knots => Math.min(100, knots / data.limit * 50) + "%";
    const judged = t && t.speed !== null, flagged = t && t.verdict === "flagged";
    lane.className = "lane" + (flagged ? " flagged" : t && t === data.steps[step - 1] ? " now" : "");
    value.className = "value" + (flagged ? " flagged" : "");
    lane.querySelector("i").style.width = judged ? part(t.speed) : "0";
    lane.querySelector("u").hidden = !t || t.reported === null;
    if (t) lane.querySelector("u").style.left = part(t.reported);
    value.textContent = judged ? t.shown + " kn" : t && t.verdict === "not judged" ? "silent" : "–";
  }

  // While playing: what the rule flagged so far. At the end: how that compares with the truth.
  // Real reports have no answer key, so there the list stays what the rule flagged.
  function drawFindings(revealed) {
    revealed = revealed && !data.real;
    const shown = revealed ? data.findings : data.events.filter(e => e.step < step);
    $("found-title").textContent = revealed ? "How the rule did" : hintOnly() && !playing ? "Your turn" : `Flags after ${step} of ${data.steps.length} reports`;
    $("totals").hidden = !revealed;
    $("totals").innerHTML = data.totals.map(([count, name]) => `<div><b>${count}</b><span>${name}</span></div>`).join("");
    $("reset").hidden = !data.own || !data.own.moved;
    $("note").textContent = data.note;
    $("earth").hidden = !revealed; // the file holds the answers
    $("empty").hidden = revealed || shown.length > 0;
    $("empty").textContent = hintOnly() ? "Drag a ship on the map, or select one and click where its report should be." : step ? "Nothing flagged so far." : "Flagged reports will be listed here.";
    $("findings").innerHTML = shown.map((f, i) =>
      `<li><button data-item="${i}"${chosen === i ? " aria-current='true'" : ""}><b>${f.title}`
      + (f.result ? `<em class="${f.result === "Caught" ? "" : "wrong"}">${f.result}</em>` : "")
      + `</b><span>${f.detail}</span></button></li>`).join("");
    $("findings").querySelectorAll("button").forEach((button, i) => {
      button.onclick = () => { goTo(shown[i].step + 1, i); if (innerWidth < 900) map.scrollIntoView({ block: "start" }); };
    });
  }

  // --- Faking a position ----------------------------------------------------------------------
  const hintOnly = () => data.own && !data.own.moved;
  const movedBy = () => {
    const from = data.own.reports[drag.ref];
    return `${ship(drag.ref).kind}: moved ${Math.hypot(drag.x - from.x, drag.y - from.y).toFixed(2)} nm`;
  };

  // Hold one report of a ship, and go to the moment it was sent.
  function moveTo(ref, x, y) {
    const reach = data.own.reach, within = value => Math.max(-reach, Math.min(reach, value));
    clearTimeout(sending);
    playing = finished = false; chosen = null;
    drag = { ref, x: within(x), y: within(y) };
    step = data.own.reports[ref].step;
    time = data.steps[step].time;
    draw();
  }

  // Python makes the fake report and tests it. The answer comes back through show().
  function letGo(wait = 0) {
    clearTimeout(sending);
    sending = setTimeout(() => player.choose(data.scenario, data.limit, { ship: drag.ref, x: drag.x, y: drag.y }), wait);
  }

  function addHandles() {
    $("handles").innerHTML = !data.own ? "" : data.ships.map(s =>
      `<button data-ship="${s.ref}" aria-label="Move the ${s.kind.toLowerCase()}'s report. Drag it, or use the arrow keys."></button>`).join("");
    for (const handle of $("handles").children) {
      const ref = handle.dataset.ship;
      let grabbed = null;
      handle.onpointerdown = e => {
        if (e.button) return;
        handle.setPointerCapture(e.pointerId);
        grabbed = { at: spot(e), from: handleSpot(ref), moved: false };
      };
      handle.onpointermove = e => {
        if (!grabbed) return;
        const at = spot(e), east = at.x - grabbed.at.x, north = at.y - grabbed.at.y;
        if (!grabbed.moved && Math.hypot(east, north) * unit() < 4) return; // a tap, not a drag
        grabbed.moved = true;
        moveTo(ref, grabbed.from.x + east, grabbed.from.y + north);
      };
      handle.onpointerup = handle.onpointercancel = () => {
        if (grabbed && grabbed.moved) letGo();
        else if (grabbed) { selected = ref; draw(); handle.focus({ preventScroll: true }); }
        grabbed = null;
      };
      handle.onkeydown = e => {
        const way = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] }[e.key];
        if (!way) return;
        e.preventDefault(); e.stopPropagation();
        const from = handleSpot(ref), by = e.shiftKey ? 0.5 : 0.1; // nautical miles
        moveTo(ref, from.x + way[0] * by, from.y + way[1] * by);
        letGo(400); // once the keys rest
      };
    }
  }

  // --- Playing --------------------------------------------------------------------------------
  function goTo(newStep, item = null) {
    if (drag) return; // waiting for Python
    playing = false;
    step = Math.max(0, Math.min(data.steps.length, newStep));
    time = step ? data.steps[step - 1].time : 0;
    chosen = item;
    if (step === data.steps.length) finished = true;
    draw();
  }

  function run() {
    if (drag) return;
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
      time += passed * data.pace;
      if (!next) { playing = false; finished = true; draw(); return; }
      if (next.time <= time) { time = next.time; step++; hold = HOLD[next.verdict]; draw(); }
      else drawShips();
    }
    requestAnimationFrame(frame);
  }

  // --- Setting up -----------------------------------------------------------------------------
  function show(newData) {
    const other = !data || data.scenario !== newData.scenario;
    const changed = other || drag || data.limit !== newData.limit || Boolean(data.own?.moved) !== Boolean(newData.own?.moved);
    data = newData;
    if (!changed && !data.play) return;
    clearTimeout(sending);
    drag = null;
    if (other) { selected = null; addHandles(); }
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
    $("less").hidden = $("more").hidden = !data.limits; // only a simulation can try another limit
    $("less").disabled = data.limits && data.limit <= data.limits[0];
    $("more").disabled = data.limits && data.limit >= data.limits[1];
    $("limit-note").textContent = data.limit_note;
    $("speeds").innerHTML = data.ships.map(s => `<span><i class="dot" id="dot-${s.ref}"></i>${s.kind}</span><div class="lane" id="lane-${s.ref}"><i></i><u></u><s></s></div>`
      + `<span class="value" id="value-${s.ref}"></span>`).join("") + `<span></span><span class="axis">limit ${data.limit} knots</span><span></span>`;
    drawCoast();
    drawTiles();
    if (data.own) {
      // Show the answer at once. Without a fake, wait at the first report that can be moved.
      selected = data.own.moved;
      if (selected) { finished = true; return goTo(data.findings[0].step + 1, 0); }
      return goTo(Math.min(...Object.values(data.own.reports).map(report => report.step)));
    }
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
  const setLimit = limit => {
    const ref = data.own?.moved, report = ref && data.steps[data.own.reports[ref].step];
    player.choose(data.scenario, Math.max(data.limits[0], Math.min(data.limits[1], limit)), ref ? { ship: ref, x: report.x, y: report.y } : null);
  };
  $("less").onclick = () => setLimit(data.limit - 5);
  $("more").onclick = () => setLimit(data.limit + 5);
  $("reset").onclick = () => player.choose(data.scenario, data.limit);
  // Without dragging: select a ship, then click the place for its report.
  $("chart").onclick = e => {
    if (!data.own || !selected || playing || drag) return;
    const at = spot(e);
    moveTo(selected, at.x, at.y);
    letGo();
  };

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
