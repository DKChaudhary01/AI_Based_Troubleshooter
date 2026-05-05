import React from 'react'

const INLINE_TOKEN_PATTERN = /(\[([^\]]+)\]\((https?:\/\/[^\s)]+)\))|(`([^`]+)`)|(\*\*([^*]+)\*\*)|(__(.+?)__)|(\*([^*\n]+)\*)|(_([^_\n]+)_)/g

function normalizeMarkdownishText(value) {
  let text = String(value || '').replace(/\r\n?/g, '\n').trim()
  if (!text) return ''

  text = text
    .replace(/:\s+(\d+\.\s*\*\*)/g, ':\n\n$1')
    .replace(/([^\n])\s+(\d+\.\s*\*\*)/g, '$1\n$2')
    .replace(/([^\n])\s+(\d+\.\s+[A-Z])/g, '$1\n$2')
    .replace(/([^\n])\s+([-*]\s+\*\*)/g, '$1\n$2')
    .replace(/([^\n])\s+(#{1,3}\s+)/g, '$1\n\n$2')
    .replace(/(\d+)\.\*\*/g, '$1. **')

  return text
}

function parseInline(text, keyPrefix = 'inline') {
  const value = String(text || '')
  const nodes = []
  let lastIndex = 0

  value.replace(INLINE_TOKEN_PATTERN, (match, _fullLink, linkLabel, linkUrl, _codeFull, codeText, _boldFullA, boldTextA, _boldFullB, boldTextB, _italicFullA, italicTextA, _italicFullB, italicTextB, offset) => {
    if (offset > lastIndex) {
      nodes.push(value.slice(lastIndex, offset))
    }

    if (linkUrl) {
      nodes.push(
        <a
          key={`${keyPrefix}-link-${offset}`}
          href={linkUrl}
          target="_blank"
          rel="noreferrer"
          className="assistant-rich-text__link"
        >
          {linkLabel}
        </a>,
      )
    } else if (codeText) {
      nodes.push(
        <code key={`${keyPrefix}-code-${offset}`} className="assistant-rich-text__code">
          {codeText}
        </code>,
      )
    } else if (boldTextA || boldTextB) {
      nodes.push(
        <strong key={`${keyPrefix}-strong-${offset}`} className="assistant-rich-text__strong">
          {boldTextA || boldTextB}
        </strong>,
      )
    } else if (italicTextA || italicTextB) {
      nodes.push(
        <em key={`${keyPrefix}-em-${offset}`} className="assistant-rich-text__em">
          {italicTextA || italicTextB}
        </em>,
      )
    } else {
      nodes.push(match)
    }

    lastIndex = offset + match.length
    return match
  })

  if (lastIndex < value.length) {
    nodes.push(value.slice(lastIndex))
  }

  return nodes.length > 0 ? nodes : [value]
}

function renderParagraphLines(text, keyPrefix) {
  const lines = String(text || '').split('\n')
  const nodes = []

  lines.forEach((line, index) => {
    if (index > 0) {
      nodes.push(<br key={`${keyPrefix}-break-${index}`} />)
    }
    nodes.push(...parseInline(line, `${keyPrefix}-${index}`))
  })

  return nodes
}

function buildBlocks(text) {
  const normalized = normalizeMarkdownishText(text)
  if (!normalized) return []

  const rawBlocks = normalized
    .split(/\n\s*\n/)
    .map((block) => block.trim())
    .filter(Boolean)

  return rawBlocks.map((block) => {
    const lines = block.split('\n').map((line) => line.trim()).filter(Boolean)

    if (lines.every((line) => /^#{1,3}\s+/.test(line))) {
      return {
        type: 'headings',
        lines,
      }
    }

    if (lines.every((line) => /^\d+\.\s+/.test(line))) {
      return {
        type: 'ordered-list',
        items: lines.map((line) => line.replace(/^\d+\.\s+/, '').trim()),
      }
    }

    if (lines.every((line) => /^[-*]\s+/.test(line))) {
      return {
        type: 'unordered-list',
        items: lines.map((line) => line.replace(/^[-*]\s+/, '').trim()),
      }
    }

    return {
      type: 'paragraph',
      text: lines.join('\n'),
    }
  })
}

export default function MessageFormattedText({ text = '', inline = false, className = '' }) {
  if (inline) {
    return <span className={className}>{parseInline(normalizeMarkdownishText(text), 'inline').map((node, index) => <React.Fragment key={`inline-fragment-${index}`}>{node}</React.Fragment>)}</span>
  }

  const blocks = buildBlocks(text)
  if (blocks.length === 0) return null

  return (
    <div className={`assistant-rich-text ${className}`.trim()}>
      {blocks.map((block, blockIndex) => {
        if (block.type === 'headings') {
          return (
            <div key={`block-${blockIndex}`} className="assistant-rich-text__heading-group">
              {block.lines.map((line, headingIndex) => {
                const match = line.match(/^(#{1,3})\s+(.+)$/)
                const level = match?.[1]?.length || 1
                const content = match?.[2] || line
                const Tag = level === 1 ? 'h1' : level === 2 ? 'h2' : 'h3'
                return (
                  <Tag key={`heading-${blockIndex}-${headingIndex}`} className={`assistant-rich-text__heading assistant-rich-text__heading--h${level}`}>
                    {parseInline(content, `heading-${blockIndex}-${headingIndex}`)}
                  </Tag>
                )
              })}
            </div>
          )
        }

        if (block.type === 'ordered-list') {
          return (
            <ol key={`block-${blockIndex}`} className="assistant-rich-text__list assistant-rich-text__list--ordered">
              {block.items.map((item, itemIndex) => (
                <li key={`ordered-${blockIndex}-${itemIndex}`} className="assistant-rich-text__list-item">
                  {parseInline(item, `ordered-${blockIndex}-${itemIndex}`)}
                </li>
              ))}
            </ol>
          )
        }

        if (block.type === 'unordered-list') {
          return (
            <ul key={`block-${blockIndex}`} className="assistant-rich-text__list assistant-rich-text__list--unordered">
              {block.items.map((item, itemIndex) => (
                <li key={`unordered-${blockIndex}-${itemIndex}`} className="assistant-rich-text__list-item">
                  {parseInline(item, `unordered-${blockIndex}-${itemIndex}`)}
                </li>
              ))}
            </ul>
          )
        }

        return (
          <p key={`block-${blockIndex}`} className="assistant-rich-text__paragraph">
            {renderParagraphLines(block.text, `paragraph-${blockIndex}`)}
          </p>
        )
      })}
    </div>
  )
}
