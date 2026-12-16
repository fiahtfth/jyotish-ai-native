import { useI18n } from "@/lib/i18n";

const starters = [
  {
    en: "What are my career strengths?", hi: "करियर में मेरी खूबियाँ क्या हैं?", hinglish: "Career mein meri strengths kya hain?",
    icon: "M3 7h18v13H3zM8 7V4h8v3M3 11q9 4 18 0M12 12v3",
  },
  {
    en: "What do I need in a relationship?", hi: "मुझे रिश्ते में क्या चाहिए?", hinglish: "Mujhe rishte mein kya chahiye?",
    icon: "M12 21 4 13C-2 6 7 0 12 7c5-7 14-1 8 6Z",
  },
  {
    en: "What does this year look like?", hi: "यह साल कैसा रहेगा?", hinglish: "Yeh saal kaisa rahega?",
    icon: "M4 5h16v16H4zM4 10h16M8 3v4m8-4v4M8 14h1m3 0h1m3 0h1M8 17h1m3 0h1",
  },
];

export default function ReadingWelcome({ greeting, prompt, note, onChoose }: {
  greeting: string;
  prompt: string;
  note: string;
  onChoose?: (text: string) => void;
}) {
  const { lang } = useI18n();
  return <section className="welcome">
    <div className="welcome-intro">
      <h1 className="font-serif-astro">{greeting}</h1>
      <p>{prompt}</p>
    </div>
    {onChoose && <div className="welcome-prompts">
      {starters.map(item => <button key={item.en} onClick={() => onChoose(item[lang])}>
        <span className="welcome-prompt-icon" aria-hidden="true">
          <svg width="18" height="18" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" strokeLinecap="round" fill="none"><path d={item.icon}/></svg>
        </span>
        <span>{item[lang]}</span>
        <svg className="welcome-prompt-arrow" width="16" height="16" viewBox="0 0 16 16" stroke="currentColor" fill="none" aria-hidden="true"><path d="M3 13 13 3H4m9 0v9"/></svg>
      </button>)}
    </div>}
    {note && <p className="welcome-note text-xs leading-relaxed">{note}</p>}
  </section>;
}
