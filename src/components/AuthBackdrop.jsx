import { useEffect, useState } from "react";
import { BG_IMAGES } from "./authImages";

const SLIDE_INTERVAL_MS = 9000;

/** Shared animated market backdrop for unauthenticated customer auth pages. */
export default function AuthBackdrop() {
  const [bgIndex, setBgIndex] = useState(0);

  useEffect(() => {
    if (BG_IMAGES.length <= 1) return undefined;
    const timer = setInterval(() => {
      setBgIndex((i) => (i + 1) % BG_IMAGES.length);
    }, SLIDE_INTERVAL_MS);
    return () => clearInterval(timer);
  }, []);

  return (
    <div className="auth-bg">
      {BG_IMAGES.map((src, i) => (
        <div
          key={src}
          className={`auth-bg-image${i === bgIndex ? " active" : ""}`}
          style={{ backgroundImage: `url(${src})` }}
        />
      ))}
      <div className="auth-overlay" />
      <div className="auth-floaters">
        <span className="floater f1">AAPL +2.45%</span>
        <span className="floater f2">TCS +1.19%</span>
        <span className="floater f3">RELIANCE +1.23%</span>
        <span className="floater f4">NIFTY 50 ▲</span>
        <span className="floater f5">INFY -0.77%</span>
        <span className="floater f6">GOLD +0.62%</span>
      </div>
      <svg className="auth-chart" viewBox="0 0 1200 400" preserveAspectRatio="none">
        <defs>
          <linearGradient id="authChartGrad" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stopColor="#60a5fa" stopOpacity="0.1" />
            <stop offset="50%" stopColor="#a78bfa" stopOpacity="0.9" />
            <stop offset="100%" stopColor="#34d399" stopOpacity="0.1" />
          </linearGradient>
          <filter id="authGlow" x="-20%" y="-20%" width="140%" height="140%">
            <feGaussianBlur stdDeviation="4" result="blur" />
            <feMerge><feMergeNode in="blur" /><feMergeNode in="SourceGraphic" /></feMerge>
          </filter>
        </defs>
        <polyline
          points="0,300 120,260 240,280 360,220 480,240 600,180 720,200 840,140 960,160 1080,100 1200,120"
          fill="none"
          stroke="url(#authChartGrad)"
          strokeWidth="2.5"
          filter="url(#authGlow)"
          className="auth-chart-line"
        />
      </svg>
      <div className="auth-grid" />
      <div className="auth-orb o1" />
      <div className="auth-orb o2" />
      <div className="auth-orb o3" />
      <div className="auth-line l1" />
      <div className="auth-line l2" />
      <div className="auth-line l3" />
      <div className="candle c1" />
      <div className="candle c2" />
      <div className="candle c3" />
      <div className="candle c4" />
      <div className="candle c5" />
    </div>
  );
}
