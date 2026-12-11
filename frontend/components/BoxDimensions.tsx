"use client";
import { useState } from "react";

const axes = ["Length", "Width", "Height"] as const;

export default function BoxDimensions() {
  const [size, setSize] = useState([300, 200, 150]);
  const [turn, setTurn] = useState(-32);
  const scaled = size.map((axis) => Math.max(2, axis * (136 / Math.max(1, ...size))));
  const [length, width, height] = scaled;
  const faces = [
    [length, height, `translateZ(${width / 2}px)`, "bg-[#d5b486]"],
    [length, height, `rotateY(180deg) translateZ(${width / 2}px)`, "bg-[#c6a572]"],
    [width, height, `rotateY(90deg) translateZ(${length / 2}px)`, "bg-[#c6a572]"],
    [width, height, `rotateY(-90deg) translateZ(${length / 2}px)`, "bg-[#b18d5c]"],
    [length, width, `rotateX(90deg) translateZ(${height / 2}px)`, "bg-[#e1c49a]"],
    [length, width, `rotateX(-90deg) translateZ(${height / 2}px)`, "bg-[#b18d5c]"],
  ] as const;
  return <fieldset className="grid gap-3">
    <legend className="text-sm font-medium">Box dimensions (mm)</legend>
    <div className="grid grid-cols-3 gap-2">
      {axes.map((axis, i) => <label key={axis} className="grid gap-1 text-sm">{axis}
        <input name={axis.toLowerCase()} type="number" min={1} max={10000} defaultValue={size[i]} required
          onChange={(event) => setSize((current) => current.map((value, index) => index === i ? Number(event.target.value) || 1 : value))}
          className="field min-w-0" />
      </label>)}
    </div>
    <div className="grid h-48 place-items-center rounded border border-line bg-bone [perspective:520px]" aria-hidden="true">
      <div style={{ transform: `rotateX(-24deg) rotateY(${turn}deg)`, transformStyle: "preserve-3d" }}>
        {faces.map(([w, h, transform, color], i) => <div key={i} className={`absolute border border-[#6f5639] ${color}`}
          style={{ width: w, height: h, marginLeft: -w / 2, marginTop: -h / 2, transform, backfaceVisibility: "hidden" }} />)}
      </div>
    </div>
    <label className="grid gap-1 text-sm">Rotate 3D preview<input type="range" min={-180} max={180} value={turn} onChange={(e) => setTurn(Number(e.target.value))} /></label>
  </fieldset>;
}
