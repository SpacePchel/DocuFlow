const player = document.querySelector("video")
const start = document.querySelector("#play")
const sections = Array.from(document.querySelectorAll("[data-t]"))

function openFilm() {
  start.hidden = true
  player.controls = true
  player.play().catch(() => { start.hidden = false })
}
start.hidden = false
player.controls = false
start.addEventListener("click", openFilm)
player.addEventListener("play", () => {
  start.hidden = true
  player.controls = true
})
sections.forEach(link => link.addEventListener("click", event => {
  if (event.ctrlKey || event.shiftKey || event.metaKey || event.altKey) return
  event.preventDefault()
  player.currentTime = Number(link.dataset.t)
  openFilm()
  if (player.getBoundingClientRect().top < 0) player.scrollIntoView({block:"start"})
}))
player.addEventListener("timeupdate", () => {
  const active = sections.filter(a => Number(a.dataset.t) <= player.currentTime).pop()
  for (const a of sections) {
    if (a === active) a.setAttribute("aria-current", "true")
    else a.removeAttribute("aria-current")
  }
})
