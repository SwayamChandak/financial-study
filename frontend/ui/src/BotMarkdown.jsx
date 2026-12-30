import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import remarkMath from 'remark-math'
import rehypeKatex from 'rehype-katex'
import rehypeHighlight from 'rehype-highlight'
import 'katex/dist/katex.min.css'
import 'github-markdown-css/github-markdown-dark.css'
import 'highlight.js/styles/github-dark.css'
import { normalizeMathDelimiters } from './markdown'

export default function BotMarkdown({ text }) {
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm, remarkMath]}
      rehypePlugins={[rehypeKatex, rehypeHighlight]}
    >
      {normalizeMathDelimiters(text)}
    </ReactMarkdown>
  )
}
