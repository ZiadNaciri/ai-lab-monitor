const isLive = document.documentElement.dataset.mode === "live"
const find = (id) => document.getElementById(id)
const timeZone = isLive ? undefined : "UTC"
const dateFormat = new Intl.DateTimeFormat(undefined, {
  month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", timeZone
})
const timeFormat = new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit", timeZone })
const labels = { up: "Online", warn: "Check", down: "Offline", unknown: "Unknown" }

function node(tag, name, text) {
  const element = document.createElement(tag)
  if (name) element.className = name
  if (text !== undefined) element.textContent = text
  return element
}

function showTime(element, value, format = dateFormat) {
  if (!value || Number.isNaN(Date.parse(value))) {
    element.textContent = "—"
    element.removeAttribute("datetime")
    return
  }
  const date = new Date(value)
  element.dateTime = date.toISOString()
  element.title = dateFormat.format(date) + (isLive ? "" : " UTC")
  element.textContent = format.format(date)
}

function updateHealth(services, warnings) {
  const online = services.filter((service) => service.state === "up").length
  const health = find("health")
  const needsAttention = warnings.length > 0 || online !== services.length
  health.dataset.state = services.length === 0 ? "unknown" : needsAttention ? "warn" : "up"
  find("health-title").textContent = services.length === 0 ? "Status unavailable" :
    needsAttention ? "Lab needs attention" : "All services operational"
  find("health-detail").textContent = warnings[0] ?? `${online} of ${services.length} services online`
}

function renderMetric(id, metric, options) {
  const card = find(id)
  const available = Number.isFinite(metric.value)
  const reading = card.querySelector(".reading")
  reading.replaceChildren(document.createTextNode(available ? metric.value.toFixed(options.digits) : "—"))
  if (available && options.unit) reading.append(node("small", "", options.unit))
  card.dataset.alert = available && options.alert
  card.querySelector(".metric-context").textContent = available ? options.context : "Measurement unavailable"

  const bars = card.querySelector(".spark")
  const samples = metric.samples.filter(Number.isFinite)
  const ceiling = Math.max(options.scale ?? 0, ...samples, 0.1)
  bars.replaceChildren(...samples.map((value) => {
    const bar = node("span")
    bar.style.setProperty("--height", `${Math.max(4, value / ceiling * 100)}%`)
    return bar
  }))
}

function renderServices(services) {
  find("services").replaceChildren(...services.map((service) => {
    const row = node("li")
    const detail = node("div")
    detail.append(node("span", "service-name", service.name), node("p", "service-detail", service.detail))
    const badge = node("span", "status", labels[service.state] ?? labels.unknown)
    badge.dataset.state = service.state
    row.append(detail, badge)
    return row
  }))
}

function renderTimeline(events) {
  const rows = events.map((event) => {
    const row = node("li", "event")
    row.dataset.state = event.state
    const info = node("div")
    info.append(node("span", "event-title", event.title), node("p", "event-detail", event.detail))
    const time = node("time")
    showTime(time, event.time, timeFormat)
    row.append(info, time)
    return row
  })
  find("timeline").replaceChildren(...(rows.length ? rows : [node("li", "empty", "No recovery records found.")]))
}

function renderSnapshot(snapshot) {
  const { memory, storage, load } = snapshot.metrics
  renderMetric("memory", memory, {
    digits: 1, unit: "GiB", scale: memory.total, alert: memory.value < 2,
    context: Number.isFinite(memory.total) ? `Available of ${memory.total.toFixed(1)} GiB` : "Available in WSL"
  })
  renderMetric("storage", storage, {
    digits: 0, unit: "GiB", alert: storage.value < 20 || (Number.isFinite(storage.percent) && storage.percent < 10),
    scale: storage.percent > 0 ? storage.value / storage.percent * 100 : null,
    context: Number.isFinite(storage.percent) ? `${storage.percent.toFixed(0)}% free on C drive` : "Free on C drive"
  })
  renderMetric("load", load, { digits: 2, scale: 1, alert: false, context: "1-minute load average" })
  renderServices(snapshot.services)
  renderTimeline(snapshot.timeline)
  showTime(find("snapshot-time"), snapshot.sampled_at)
  updateHealth(snapshot.services, snapshot.warnings)
  const backup = find("backup-status")
  const verified = snapshot.backup?.verified_at
  backup.hidden = !isLive && !verified
  backup.dataset.verified = Boolean(verified)
  const label = isLive ? "Local backup verified" : "Sample backup verified"
  backup.textContent = verified
    ? `${label} · ${dateFormat.format(new Date(verified))}`
    : "No verified local backup"
}

function renderBenchmarks(data) {
  find("benchmark-setup").textContent = data.setup
  find("benchmark-note").textContent = data.note
  const rates = data.models.map((model) => model.tokens / model.seconds)
  const ceiling = Math.ceil(Math.max(...rates))
  const rows = data.models.map((model, index) => {
    const row = node("div", "benchmark-row")
    const track = node("div", "track")
    track.setAttribute("aria-hidden", "true")
    const bar = node("span", "bar")
    bar.style.setProperty("--width", `${rates[index] / ceiling * 100}%`)
    track.append(bar)
    const rate = node("span", "benchmark-value", rates[index].toFixed(1))
    rate.setAttribute("aria-label", `${rates[index].toFixed(1)} output tokens per second`)
    row.append(node("span", "benchmark-model", model.name), track, rate)
    const metrics = node("dl", "benchmark-metrics")
    metrics.setAttribute("aria-label", `Benchmark details for ${model.name}`)
    for (const [label, value] of [
      ["Tasks passed", Number.isFinite(model.passed) && model.total > 0 ? `${model.passed} / ${model.total}` : null],
      ["Cases passed", Number.isFinite(model.cases_passed) && model.cases_total > 0 ? `${model.cases_passed} / ${model.cases_total}` : null],
      ["Median first token", Number.isFinite(model.ttft_seconds) ? `${model.ttft_seconds.toFixed(2)} s` : null],
      ["Median full response", Number.isFinite(model.median_response_seconds) ? `${model.median_response_seconds.toFixed(1)} s` : null],
      ["Peak Windows RAM in use", Number.isFinite(model.peak_ram_gib) ? `${model.peak_ram_gib.toFixed(1)} GiB` : null],
    ]) {
      if (value === null) continue
      const metric = node("div")
      metric.append(node("dt", "", label), node("dd", "", value))
      metrics.append(metric)
    }
    if (metrics.childElementCount) row.append(metrics)
    row.title = `${model.tokens} output tokens in ${model.seconds.toFixed(2)} seconds`
    return row
  })
  find("benchmarks").replaceChildren(...rows)
}

async function getData(path) {
  const response = await fetch(path, { cache: isLive ? "no-store" : "default" })
  if (!response.ok) throw new Error(`Request failed (${response.status})`)
  return response.json()
}

let liveRequest = false
async function refreshLive() {
  if (liveRequest) return
  liveRequest = true
  try {
    renderSnapshot(await getData("./api/snapshot"))
  } catch {
    updateHealth([], ["The live snapshot could not be refreshed."])
  } finally {
    liveRequest = false
  }
}

async function startDemo() {
  try {
    const sample = await getData("./demo.json")
    renderSnapshot(sample)
    const button = find("simulate")
    let simulated = false
    button.hidden = false
    button.setAttribute("aria-pressed", "false")
    button.addEventListener("click", () => {
      simulated = !simulated
      button.setAttribute("aria-pressed", String(simulated))
      button.lastChild.textContent = simulated ? " Reset simulation" : " Simulate a service failure"
      const outage = {
        time: new Date(Date.parse(sample.sampled_at) + 60_000).toISOString(),
        title: "LM Studio missed a health check", detail: "Simulated local API outage", state: "down"
      }
      renderSnapshot(simulated ? {
        ...sample,
        services: sample.services.map((service) => service.id === "model" ? {
          ...service, state: "down", detail: "Simulated API outage"
        } : service),
        timeline: [outage, ...sample.timeline],
        warnings: ["LM Studio is offline in this simulation."]
      } : sample)
    })
  } catch {
    updateHealth([], ["The demo snapshot could not be loaded."])
  }
}

if (isLive) {
  find("mode").lastChild.textContent = " Live lab"
  find("footer-note").textContent = "Resources update with the scheduled monitor. Service checks refresh every minute while this page is open."
  refreshLive()
  setInterval(() => { if (!document.hidden) refreshLive() }, 60_000)
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refreshLive() })
} else {
  startDemo()
}

getData("./benchmarks.json").then(renderBenchmarks).catch(() => {
  find("benchmark-setup").textContent = "Benchmark results could not be loaded."
})
