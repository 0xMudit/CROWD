const paths: Record<string, string> = {
  all: 'M9 9h19v19H9z M36 9h19v19H36z M9 36h19v19H9z M36 36h19v19H36z',
  art: 'M21 7h22l-4 10c0 8 14 10 14 23q0 10-10 17H21Q11 50 11 40c0-13 14-15 14-23z M24 17h16 M13 34q9 0 19 10 10-10 19-10 M14 48h36',
  collectibles: 'M10 15l35-8 9 40-35 8z M24 24l6-6 9 3 4 10-8 12-13-8z',
  electronics: 'M12 10h40v34H12z M12 44l-6 9h52l-6-9 M26 36l12-18',
  fashion: 'M22 8Q32 21 42 8l16 10-7 13-7-4v29H20V27l-7 4-7-13z',
  home: 'M14 31V18q0-8 8-8h20q8 0 8 8v13 M16 40V29a5 5 0 0 0-10 0v18q0 4 5 4h42q5 0 5-4V29a5 5 0 0 0-10 0v11z M14 51v5 M50 51v5',
  music: 'M34 23L48 9l7 7-14 14q4 9-6 12c-2 12-13 18-22 9S10 31 22 29q3-10 12-6z M28 31a4 4 0 1 0 0 8 4 4 0 1 0 0-8 M17 40l7 7 M48 9l4-5 8 8-5 4',
  sports: 'M32 7a25 25 0 1 0 0 50 25 25 0 1 0 0-50 M32 7v50 M7 32h50 M16 13q21 19 0 38 M48 13q-21 19 0 38',
  watches: 'M21 16l2-12h18l2 12 M21 48l2 12h18l2-12 M32 13a19 19 0 1 0 0 38 19 19 0 1 0 0-38 M32 20v12l9 5 M52 29h3v6h-3',
};

export default function CategoryArt({ name }: { name: string }) {
  return <svg className={`category-art art-${Object.hasOwn(paths, name) ? name : 'all'}`} viewBox="0 0 64 64" aria-hidden="true">
    <path d={Object.hasOwn(paths, name) ? paths[name] : paths.all} stroke="currentColor" strokeWidth="2.5" strokeLinejoin="round" strokeLinecap="round" fill="none" />
  </svg>;
}
