"use client";

// LLM 文本渲染：**强调段** → 红色字体（仿真声明等），其余原样。
// 纯展示层处理——引文核验与数字一致性仍在后端原始文本上进行，不受影响。
export default function FormattedText({
  text,
  className,
}: {
  text: string;
  className?: string;
}) {
  const parts = text.split("**");
  return (
    <div className={className}>
      {parts.map((part, i) =>
        i % 2 === 1 ? (
          <span key={i} className="font-medium text-red-600">
            {part}
          </span>
        ) : (
          <span key={i}>{part}</span>
        )
      )}
    </div>
  );
}
