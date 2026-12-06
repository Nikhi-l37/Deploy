import React from 'react';

export default function DeployatLogo({ className = "" }) {
  return (
    <div className={`inline-flex flex-col items-stretch select-none ${className}`}>
      <span className="text-xl font-extrabold text-[#f0f6fc] tracking-tight leading-none">
        Deployat
      </span>
      <div className="flex items-center w-full mt-1">
        <span className="flex-1 h-[2.5px] rounded-l-full bg-gradient-to-r from-[#238636] to-[#3fb950]" />
        <svg
          className="w-2.5 h-2.5 -ml-1 shrink-0 text-[#3fb950]"
          viewBox="0 0 10 10"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
        >
          <path
            d="M2 1.5L8 5L2 8.5"
            stroke="currentColor"
            strokeWidth="2.2"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </div>
    </div>
  );
}
