import React from "react";
import scorpionVideo from "../assets/scorpion.mp4";

const RIGHT_EMBERS = [
  { right: "4%", bottom: "6%", size: 7, delay: "0s", dur: "4.6s", blur: "2px" },
  { right: "9%", bottom: "11%", size: 5, delay: "0.7s", dur: "5.2s", blur: "1px" },
  { right: "14%", bottom: "4%", size: 8, delay: "1.4s", dur: "4.8s", blur: "2.5px" },
  { right: "6%", bottom: "20%", size: 4, delay: "2.1s", dur: "5.8s", blur: "1px" },
  { right: "18%", bottom: "14%", size: 6, delay: "0.4s", dur: "6.1s", blur: "1.5px" },
  { right: "23%", bottom: "7%", size: 5, delay: "1.9s", dur: "5.0s", blur: "1.5px" },
  { right: "3%", bottom: "30%", size: 4, delay: "2.8s", dur: "5.4s", blur: "1px" },
  { right: "12%", bottom: "26%", size: 7, delay: "1.1s", dur: "6.4s", blur: "2px" },
];

/**
 * Full-height left-corner Scorpion video + matching right-side glowing ember particles.
 */
export function ScorpionBackgroundStage({ analyzing = false }) {
  return (
    <div className={`scorpion-bg-stage ${analyzing ? "is-scanning" : ""}`} aria-hidden="true">
      <div className="scorpion-corner-video-wrap">
        <video
          src={scorpionVideo}
          autoPlay
          loop
          muted
          playsInline
          className="scorpion-corner-video"
        />
      </div>

      {/* Matching glowing red/orange fire embers on the right side */}
      <div className="right-embers-layer">
        {RIGHT_EMBERS.map((e, idx) => (
          <span
            key={idx}
            className="ember-dot"
            style={{
              right: e.right,
              bottom: e.bottom,
              width: `${e.size}px`,
              height: `${e.size}px`,
              animationDelay: e.delay,
              animationDuration: e.dur,
              filter: `blur(${e.blur})`,
            }}
          />
        ))}
      </div>
    </div>
  );
}
