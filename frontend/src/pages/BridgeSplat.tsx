import hero from "../assets/bridge-v1-hero.webp"
import SplatPage, { type SplatConfig } from "./SplatPage"

// The stone bridge, cycle 16 (COI-6309). A temporary page: it comes down on 2027-01-27 with its splat, unless Kai keeps it.
// Taking it down is deleting this file, its test, the still, the BridgeSplat line in routes.tsx, its entry in
// data/spa_routes.json, its line in link_preview_pages.STATIC, and docs/frontend/bridge-splat.md.
export const SPLAT_URL = "https://files.coilysiren.me/eco/tmp/2027-01-27/bridge-v1.sog"

export const BRIDGE: SplatConfig = {
  slug: "bridge",
  subject: "the stone bridge",
  title: "Stone bridge",
  caption: "A mortared-stone bridge on piers, with a stone windmill building at its north end, over the river south-east of Riverton, cycle 16.",
  hero,
  heroAlt: "The stone bridge and its windmill building over the river, a still from the 3D capture.",
  splatUrl: SPLAT_URL,
  size: "7.5 MB",
  facts: [
    ["Frames", "188 captured, 170 registered"],
    ["Training", "15,000 steps"],
    ["Splats", "482,330"],
    ["Length", "About 130 blocks"],
    ["Quality", "A test capture. The far bank smears, and a full-quality capture replaces it later."],
  ],
  // The start camera is the west side, along the span: the bridge runs along z, about 130 blocks, with its deck at about y 8.
  // The zoom range and far clip are the terrace farms', whose footprint is the same size.
  view: {
    name: "bridge",
    target: [0, 8, 0],
    reference: [-110, 45, -30],
    fov: 50,
    distanceRange: [15, 400],
    farClip: 2000,
  },
  // No link to the cycle 14 index: this page is not on it, and nothing leads from it either.
  back: null,
}

export default function BridgeSplat() {
  return <SplatPage config={BRIDGE} />
}
