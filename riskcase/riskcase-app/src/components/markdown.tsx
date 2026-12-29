"use client";

// 报告/回答 markdown 渲染（react-markdown + GFM 表格）
// v30：报告排版打磨——标题/表格/列表样式分级，具备报告可读性
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

export default function Markdown({
  text,
  className,
}: {
  text: string;
  className?: string;
}) {
  return (
    <div className={className}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          h2: (props) => (
            <h2
              {...props}
              className="mt-6 mb-3 border-b border-slate-200 pb-1.5 text-base font-bold text-slate-900"
            />
          ),
          h3: (props) => (
            <h3
              {...props}
              className="mt-5 mb-2 text-sm font-bold text-cyan-800"
            />
          ),
          strong: (props) => (
            <strong {...props} className="font-bold text-slate-900" />
          ),
          table: (props) => (
            <div className="my-3 overflow-x-auto rounded-lg border border-slate-200">
              <table
                {...props}
                className="w-full border-collapse text-xs sm:text-sm"
              />
            </div>
          ),
          th: (props) => (
            <th
              {...props}
              className="border-b border-slate-200 bg-slate-50 px-3 py-2 text-left font-semibold text-slate-600"
            />
          ),
          td: (props) => (
            <td
              {...props}
              className="border-b border-slate-100 px-3 py-2 align-top tabular-nums"
            />
          ),
          li: (props) => (
            <li {...props} className="my-0.5 leading-relaxed" />
          ),
          p: (props) => (
            <p {...props} className="my-2 leading-relaxed" />
          ),
          details: (props) => (
            <details
              {...props}
              className="my-3 rounded-lg border border-slate-200 bg-slate-50/60 p-3"
            />
          ),
          summary: (props) => (
            <summary
              {...props}
              className="cursor-pointer text-sm font-medium text-slate-600 marker:content-none hover:text-slate-900"
            />
          ),
        }}
      >
        {text}
      </ReactMarkdown>
    </div>
  );
}
