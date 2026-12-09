import React from 'react';

export default function DeployatLogo({ className = "" }) {
  return (
    <div className={`inline-flex items-center select-none ${className}`}>
      <span className="text-xl font-extrabold text-[#f0f6fc] tracking-tight leading-none">
        Deployat
      </span>
    </div>
  );
}
