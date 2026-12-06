import React from 'react';

export default function DeployatLogo({ className = "w-8 h-8" }) {
  return (
    <div
      className={`${className} rounded-lg bg-gradient-to-br from-[#2ea043] via-[#238636] to-[#196c2e] border border-[#3fb950]/40 flex items-center justify-center shrink-0 shadow-[0_2px_10px_rgba(35,134,54,0.35)] transition-transform hover:scale-105`}
    >
      <svg className="w-[70%] h-[70%]" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
        {/* Stylized container dock base */}
        <path
          d="M4.5 15.5L12 19.5L19.5 15.5"
          stroke="#a7f3d0"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        {/* Upward deploy arrow / launch spire */}
        <path
          d="M12 4L6.5 12.2H10.2V15.5H13.8V12.2H17.5L12 4Z"
          fill="#ffffff"
        />
      </svg>
    </div>
  );
}
