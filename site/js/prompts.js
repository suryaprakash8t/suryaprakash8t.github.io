/* Prompt assistant: deterministic templates (no AI call). Builds image-preserving prompts. */
S.prompts = {
  PRESERVE: "Preserve the original architecture, objects, colours and layout exactly as in the image. Do not add, remove or change any objects or the scene. Smooth, steady, natural motion.",
  NEGATIVE: "flickering, distortion, warping, morphing, melting, new objects, extra people, text, watermark, sudden zoom, jump cuts, unnatural motion, blurry, low quality, deformed",
  categories: {
    restaurant: { label: "Restaurants & cafés", style: "warm, inviting restaurant atmosphere, soft ambient lighting, gentle steam and candle flicker",
      examples: ["Elegant dining room with set tables and warm lights", "Plated dish on the table with light steam rising", "Café counter with soft window light and a gentle drift of steam"] },
    hotel: { label: "Hotels & luxury", style: "luxury hospitality, refined and calm, soft natural daylight, subtle reflections on surfaces",
      examples: ["Hotel lobby with marble floor and chandelier", "Hotel suite bedroom with sheer curtains moving slightly", "Infinity pool at golden hour with gentle water ripples"] },
    realestate: { label: "Real estate", style: "bright, clean real-estate walkthrough look, true-to-life colours, steady and level camera",
      examples: ["Modern living room with large windows", "Kitchen with island and pendant lights", "Exterior of the house with a quiet garden and soft breeze in the leaves"] },
    product: { label: "Product ads", style: "premium product advertisement, crisp highlights, soft studio lighting, clean background",
      examples: ["Product on a pedestal with a slow light sweep across it", "Bottle with subtle reflections and tiny floating particles", "Watch on a dark surface with a gentle glint"] },
    cinematic: { label: "Cinematic scenes", style: "cinematic look, soft depth of field, natural film-like lighting, gentle atmospheric motion",
      examples: ["Wide establishing shot with drifting clouds and light haze", "Quiet street at dusk with warm window lights", "Mountain landscape with slow moving mist"] }
  },
  motions: {
    push: { label: "Slow push-in", text: "smooth slow cinematic push-in camera movement", svd: 120 },
    pull: { label: "Slow pull-out", text: "smooth slow cinematic pull-out camera movement", svd: 120 },
    panl: { label: "Pan left", text: "gentle slow camera pan to the left", svd: 110 },
    panr: { label: "Pan right", text: "gentle slow camera pan to the right", svd: 110 },
    tilt: { label: "Tilt up", text: "gentle slow camera tilt upward", svd: 110 },
    orbit: { label: "Slow orbit", text: "slow smooth orbiting camera movement around the main subject", svd: 150 },
    still: { label: "Static + ambient motion", text: "locked-off static camera with only subtle ambient motion", svd: 60 }
  },
  build({ category, motion, subject, preserve }) {
    const c = this.categories[category], m = this.motions[motion];
    return [subject && subject.trim().replace(/\.$/, ""), c.style, m.text, preserve ? this.PRESERVE : ""].filter(Boolean).join(". ") + ".";
  },
  mount(el, onApply) {
    const opts = o => Object.entries(o).map(([k, v]) => `<option value="${k}">${S.esc(v.label)}</option>`).join("");
    el.innerHTML = `<div class="row"><div><label>Business type</label><select id="aCat">${opts(this.categories)}</select></div><div><label>Camera motion</label><select id="aMot">${opts(this.motions)}</select></div></div>
      <label>What is in the image (optional)</label><input id="aSub" type="text" placeholder="e.g. rooftop restaurant with city lights">
      <label style="display:flex;gap:8px;align-items:center;font-weight:500"><input type="checkbox" id="aPre" checked style="width:auto"> Add image-preservation instructions</label>
      <div class="chips" id="aEx"></div>
      <div style="margin-top:10px;display:flex;gap:8px"><button class="btn sm" id="aBuild" type="button">Use this prompt</button><button class="btn sec sm" id="aClose" type="button">Close</button></div>`;
    const ex = () => { const c = this.categories[el.querySelector("#aCat").value]; el.querySelector("#aEx").innerHTML = c.examples.map(t => `<span class="chip" data-ex="${S.esc(t)}">${S.esc(t)}</span>`).join(""); };
    el.querySelector("#aCat").onchange = ex; ex();
    el.addEventListener("click", e => { const c = e.target.closest("[data-ex]"); if (c) el.querySelector("#aSub").value = c.dataset.ex; });
    el.querySelector("#aBuild").onclick = () => {
      const category = el.querySelector("#aCat").value, motion = el.querySelector("#aMot").value, preserve = el.querySelector("#aPre").checked;
      onApply({ prompt: this.build({ category, motion, subject: el.querySelector("#aSub").value, preserve }), negative: this.NEGATIVE, svdMotion: this.motions[motion].svd });
    };
    el.querySelector("#aClose").onclick = () => el.classList.add("hidden");
  }
};
