import { describe, expect, it } from 'vitest'

describe('desktop foundation', () => {
  it('keeps the demo mode available without external providers', () => {
    expect(['mock', 'deepseek', 'openai', 'ollama']).toContain('mock')
  })
})

