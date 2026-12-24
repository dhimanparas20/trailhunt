/** A small emoji panel for chats: the ones people on trips actually use. */

const GROUPS: { label: string; emojis: string[] }[] = [
  {
    label: "Smileys",
    emojis: ["😀", "😂", "🤣", "😊", "😍", "🥰", "😘", "😎", "🤩", "🥳", "😇", "🙂", "😉", "😋", "🤔", "🙄", "😴", "😅", "😬", "🥺", "😢", "😭", "😡", "🤯", "🥶", "🥵"],
  },
  {
    label: "Hands and hearts",
    emojis: ["👋", "👍", "👎", "👏", "🙌", "🙏", "🤝", "💪", "✌️", "🤞", "👌", "🤙", "❤️", "🧡", "💚", "💙", "💜", "💔", "🔥", "✨", "🎉", "💯"],
  },
  {
    label: "On the trail",
    emojis: ["🏔️", "⛰️", "🏕️", "⛺", "🥾", "🎒", "🧭", "🗺️", "🌄", "🌅", "🌲", "🌊", "🏖️", "❄️", "☀️", "🌧️", "🌈", "⭐", "🚗", "🚌", "🚆", "✈️", "🏍️", "📸", "☕", "🍕", "🍜", "🍻", "💧", "🔦", "⏰", "✅"],
  },
];

export function EmojiPicker({ onPick }: { onPick: (emoji: string) => void }) {
  return (
    <div role="group" aria-label="Emojis" className="well mb-2 max-h-52 overflow-y-auto overscroll-contain rounded-2xl p-3">
      {GROUPS.map((group) => (
        <div key={group.label} className="mb-2 last:mb-0">
          <p className="px-1 text-xs font-semibold text-muted">{group.label}</p>
          <div className="grid grid-cols-[repeat(auto-fill,minmax(2.75rem,1fr))]">
            {group.emojis.map((emoji) => (
              <button
                key={emoji}
                type="button"
                aria-label={`Add ${emoji}`}
                onClick={() => onPick(emoji)}
                className="press flex h-11 items-center justify-center rounded-xl text-2xl hover:bg-glass-2"
              >
                {emoji}
              </button>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}
