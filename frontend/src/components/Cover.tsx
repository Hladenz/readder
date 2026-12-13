import { useState } from "react";

const tints = ["#2c5241", "#4a3a5c", "#5c3a32", "#2f4a5c", "#5c5232"];

export default function Cover({ src, title, author, className = "" }: { src: string; title: string; author: string; className?: string }) {
  const [broken, setBroken] = useState(!src);
  const tint = tints[[...title].reduce((a, c) => a + c.charCodeAt(0), 0) % tints.length];
  return (
    <div className={`book aspect-[2/3] ${className}`} style={{ background: tint }}>
      {!broken ? (
        <img src={src} alt="" loading="lazy" onError={() => setBroken(true)}
          onLoad={(e) => e.currentTarget.naturalWidth < 10 && setBroken(true)} />
      ) : (
        <div className="flex h-full flex-col justify-between p-[12%] pl-[16%]">
          <p className="font-serif text-[clamp(11px,1.1vw,17px)] leading-tight font-semibold text-paper text-balance">{title}</p>
          <p className="text-[10px] text-paper/70">{author}</p>
        </div>
      )}
    </div>
  );
}
