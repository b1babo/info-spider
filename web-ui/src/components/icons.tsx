// 图标（16px 描边风格 SVG，移植自原型）
import type { ReactNode } from "react";

interface IconProps {
  size?: number;
  vb?: number;
  sw?: number;
  children?: ReactNode;
}

function I({ children, size = 16, vb = 24, sw = 2 }: IconProps) {
  return (
    <svg width={size} height={size} viewBox={`0 0 ${vb} ${vb}`} fill="none"
      stroke="currentColor" strokeWidth={sw} strokeLinecap="round" strokeLinejoin="round"
      style={{ flex: "none" }} aria-hidden="true">
      {children}
    </svg>
  );
}

export const IconHome = (p: IconProps) => (
  <I {...p}><path d="M3 10.5 12 3l9 7.5" /><path d="M5 9.5V21h5v-6h4v6h5V9.5" /></I>
);
export const IconDatabase = (p: IconProps) => (
  <I {...p}><ellipse cx="12" cy="5.5" rx="8" ry="3" /><path d="M4 5.5v13c0 1.7 3.6 3 8 3s8-1.3 8-3v-13" /><path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3" /></I>
);
export const IconTasks = (p: IconProps) => (
  <I {...p}><path d="M8 6h13M8 12h13M8 18h13" /><rect x="3" y="4.5" width="2.6" height="2.6" rx=".6" /><rect x="3" y="10.5" width="2.6" height="2.6" rx=".6" /><rect x="3" y="16.5" width="2.6" height="2.6" rx=".6" /></I>
);
export const IconSearch = (p: IconProps) => (
  <I {...p}><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></I>
);
export const IconDownload = (p: IconProps) => (
  <I {...p}><path d="M12 3v12" /><path d="m7 11 5 5 5-5" /><path d="M4 21h16" /></I>
);
export const IconExternal = (p: IconProps) => (
  <I {...p}><path d="M14 4h6v6" /><path d="M20 4 10 14" /><path d="M18 13v6a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h6" /></I>
);
export const IconBack = (p: IconProps) => (
  <I {...p}><path d="M19 12H5" /><path d="m11 18-6-6 6-6" /></I>
);
export const IconArrowUp = (p: IconProps) => (
  <I {...p}><path d="M12 19V5" /><path d="m6 11 6-6 6 6" /></I>
);
export const IconArrowRight = (p: IconProps) => (
  <I {...p}><path d="M5 12h14" /><path d="m13 6 6 6-6 6" /></I>
);
export const IconTrend = (p: IconProps) => (
  <I {...p}><path d="M3 17l6-6 4 4 8-8" /><path d="M15 7h6v6" /></I>
);
export const IconEye = (p: IconProps) => (
  <I {...p}><path d="M2 12s3.5-6.5 10-6.5S22 12 22 12s-3.5 6.5-10 6.5S2 12 2 12Z" /><circle cx="12" cy="12" r="2.8" /></I>
);
export const IconHeart = (p: IconProps) => (
  <I {...p}><path d="M12 20.5C7 16.5 3.5 13.3 3.5 9.6 3.5 7 5.5 5 8 5c1.6 0 3.1.8 4 2.1C12.9 5.8 14.4 5 16 5c2.5 0 4.5 2 4.5 4.6 0 3.7-3.5 6.9-8.5 10.9Z" /></I>
);
export const IconReply = (p: IconProps) => (
  <I {...p}><path d="M21 12a8 8 0 0 1-8 8H4l2.5-3A8 8 0 1 1 21 12Z" /></I>
);
export const IconShare = (p: IconProps) => (
  <I {...p}><circle cx="6" cy="12" r="2.5" /><circle cx="17" cy="5.5" r="2.5" /><circle cx="17" cy="18.5" r="2.5" /><path d="m8.3 10.8 6.5-4M8.3 13.2l6.5 4" /></I>
);
export const IconBookmark = (p: IconProps) => (
  <I {...p}><path d="M6 3.5h12a1 1 0 0 1 1 1V21l-7-4-7 4V4.5a1 1 0 0 1 1-1Z" /></I>
);
export const IconClock = (p: IconProps) => (
  <I {...p}><circle cx="12" cy="12" r="8.5" /><path d="M12 7.5V12l3 2" /></I>
);
export const IconCheck = (p: IconProps) => (
  <I {...p}><path d="m4.5 12.5 5 5 10-11" /></I>
);
export const IconAlert = (p: IconProps) => (
  <I {...p}><path d="M12 3 2.5 20h19L12 3Z" /><path d="M12 10v4" /><path d="M12 17.2v.1" /></I>
);
export const IconInbox = (p: IconProps) => (
  <I {...p}><path d="M3 13.5 6.5 4h11L21 13.5V19a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 19v-5.5Z" /><path d="M3 13.5h5.5a3.5 3.5 0 0 0 7 0H21" /></I>
);
export const IconCopy = (p: IconProps) => (
  <I {...p}><rect x="9" y="9" width="12" height="12" rx="2" /><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" /></I>
);
export const IconWeb = (p: IconProps) => (
  <I {...p}><circle cx="12" cy="12" r="9" /><path d="M3 12h18" /><path d="M12 3a13.5 13.5 0 0 1 3.5 9A13.5 13.5 0 0 1 12 21a13.5 13.5 0 0 1-3.5-9A13.5 13.5 0 0 1 12 3Z" /></I>
);
export const IconBlocks = (p: IconProps) => (
  <I {...p}><rect x="4" y="4" width="7" height="7" rx="1.5" /><rect x="13" y="4" width="7" height="7" rx="1.5" /><rect x="4" y="13" width="7" height="7" rx="1.5" /><rect x="13" y="13" width="7" height="7" rx="1.5" /></I>
);
export const IconPlug = (p: IconProps) => (
  <I {...p}><path d="M9 3v5M15 3v5" /><path d="M7 8h10v3a5 5 0 0 1-5 5v0a5 5 0 0 1-5-5V8Z" /><path d="M12 16v5" /></I>
);
export const IconRefresh = (p: IconProps) => (
  <I {...p}><path d="M20 12a8 8 0 1 1-2.3-5.6" /><path d="M20 3v5h-5" /></I>
);
export const IconEdit = (p: IconProps) => (
  <I {...p}><path d="M17 3a2.8 2.8 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5L17 3Z" /></I>
);
export const IconTrash = (p: IconProps) => (
  <I {...p}><path d="M3 6h18" /><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6" /><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" /><path d="M10 11v6" /><path d="M14 11v6" /></I>
);
export const IconPlay = (p: IconProps) => (
  <I {...p}><path d="M7 4.5v15l12-7.5Z" /></I>
);
