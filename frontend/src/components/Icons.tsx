const PATHS = {
  home: 'M4 11l8-7 8 7v9h-5v-6H9v6H4z',
  play: 'M9 20h6M7 20h10v-3H7zM9 17l1-6h4l1 6M12 11a3 3 0 100-6 3 3 0 000 6z',
  review: 'M4 19V5M4 19h16M8 15l3-4 3 2 5-7',
  train: 'M12 3a9 9 0 109 9M12 8a4 4 0 104 4M12 12l8-8M16 4h4v4',
  insights: 'M5 20v-7M12 20V4M19 20v-11',
  lab: 'M9 3h6M10 3v6l-5 9a2 2 0 002 3h10a2 2 0 002-3l-5-9V3M8 15h8',
  settings: 'M4 7h10M18 7h2M4 17h2M10 17h10M16 5v4M8 15v4',
  chat: 'M4 5h16v11H10l-4 4v-4H4z',
  send: 'M12 19V5M6 11l6-6 6 6',
  stop: 'M7 7h10v10H7z',
  close: 'M6 6l12 12M18 6L6 18',
  first: 'M18 6l-7 6 7 6M7 6v12',
  prev: 'M15 6l-7 6 7 6',
  next: 'M9 6l7 6-7 6',
  last: 'M6 6l7 6-7 6M17 6v12',
  flip: 'M7 4v15M4 16l3 3 3-3M17 20V5M14 8l3-3 3 3',
  board: 'M4 4h16v16H4zM4 12h16M12 4v16',
}
export type IconName = keyof typeof PATHS

export function Icon({ name, size = 20 }: { name: IconName; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d={PATHS[name]} />
    </svg>
  )
}
