// Measure each sticker drawing's outline (without its background tile):
// for every 2px column, the topmost and bottommost drawn pixel; the
// bounding box; how much of the tile it covers. Writes shapes.json.
// usage: node measure.cjs <persona_chatbot dir> <scratchpad dir>
const path = require("path");
const fs = require("fs");
const [root, scratch] = process.argv.slice(2);
const sharp = require(path.join(root, "frontend-next", "node_modules", "sharp"));

const list = JSON.parse(fs.readFileSync(path.join(scratch, "stickers.json"), "utf8"));
const media = path.join(root, "media", "games");

function strip(svg) {
  return svg.replace(/<rect width="240" height="240"[^>]*\/>/, "");
}

(async () => {
  const out = {};
  for (const [name, rel] of Object.entries(list.pictures)) {
    const svg = strip(fs.readFileSync(path.join(media, rel), "utf8"));
    const { data, info } = await sharp(Buffer.from(svg), { density: 72 })
      .resize(240, 240)
      .ensureAlpha()
      .raw()
      .toBuffer({ resolveWithObject: true });
    const W = info.width, H = info.height;
    const top = [], bottom = [];
    let minX = W, maxX = -1, minY = H, maxY = -1, count = 0;
    for (let x = 0; x < W; x += 2) {
      let t = -1, b = -1;
      for (let y = 0; y < H; y++) {
        const a = data[(y * W + x) * 4 + 3];
        if (a > 100) {
          if (t < 0) t = y;
          b = y;
        }
      }
      top.push(t);
      bottom.push(b);
    }
    for (let y = 0; y < H; y++)
      for (let x = 0; x < W; x++)
        if (data[(y * W + x) * 4 + 3] > 100) {
          count++;
          if (x < minX) minX = x;
          if (x > maxX) maxX = x;
          if (y < minY) minY = y;
          if (y > maxY) maxY = y;
        }
    // How much of the drawing is close in colour to each season's backdrop:
    // those need a firmer rim (a mint watering can on spring green).
    const BG = { winter: [0xe4, 0xed, 0xf8], spring: [0xec, 0xf6, 0xe2], summer: [0xe1, 0xf0, 0xfb], autumn: [0xfb, 0xe8, 0xcf] };
    const clash = {};
    for (const [season, [r0, g0, b0]] of Object.entries(BG)) {
      let near = 0;
      for (let p = 0; p < W * H; p++) {
        if (data[p * 4 + 3] <= 100) continue;
        const dr = data[p * 4] - r0, dg = data[p * 4 + 1] - g0, db = data[p * 4 + 2] - b0;
        // close in colour, or close enough in brightness that only hue tells them apart
        const lum = (c) => 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
        const dl = Math.abs(lum([data[p * 4], data[p * 4 + 1], data[p * 4 + 2]]) - lum([r0, g0, b0]));
        if (Math.sqrt(dr * dr + dg * dg + db * db) < 70 || dl < 28) near++;
      }
      clash[season] = +(near / count).toFixed(3);
    }
    out[name] = { top, bottom, box: [minX, minY, maxX, maxY], cover: +(count / (W * H)).toFixed(3), clash };
  }
  fs.writeFileSync(path.join(scratch, "shapes.json"), JSON.stringify(out));
  for (const season of ["winter", "spring", "summer", "autumn"]) {
    const pool = new Set(list.seasons[season]);
    const hits = Object.entries(out).filter(([n, v]) => pool.has(n) && v.clash[season] > 0.3).map(([n, v]) => `${n}(${v.clash[season]})`);
    console.log(season, "clashing:", hits.join(" "));
  }
  const big = Object.entries(out).filter(([, v]) => v.cover > 0.6 || v.box[2] - v.box[0] > 225 && v.box[3] - v.box[1] > 225);
  console.log("measured", Object.keys(out).length, "full-tile scenes:", big.map(([n, v]) => `${n}(${v.cover})`).join(", "));
})();
