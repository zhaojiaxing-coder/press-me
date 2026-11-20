import { describe, expect, it } from 'vitest'
import { SseDecoder, parseData, type SseEvent } from './sse'

function drain(frames: string[]): SseEvent[] {
  const decoder = new SseDecoder()
  return frames.flatMap((frame) => decoder.feed(frame))
}

describe('SseDecoder', () => {
  it('解析单帧并保留 id 与事件名', () => {
    const events = drain(['id: 3\nevent: feedback\ndata: {"content":"布"}\n\n'])
    expect(events).toHaveLength(1)
    expect(events[0]).toMatchObject({ id: '3', event: 'feedback' })
    expect(parseData<{ content: string }>(events[0])).toEqual({ content: '布' })
  })

  it('跨 chunk 截断时保留残余缓冲，补齐后再出帧', () => {
    const decoder = new SseDecoder()
    expect(decoder.feed('event: feedback\ndata: {"content":"布')).toHaveLength(0)
    expect(decoder.pending).not.toBe('')

    const rest = decoder.feed('隆过滤器"}\n\n')
    expect(rest).toHaveLength(1)
    expect(parseData<{ content: string }>(rest[0])).toEqual({ content: '布隆过滤器' })
    expect(decoder.pending).toBe('')
  })

  it('一个 chunk 内含多帧时全部产出', () => {
    const events = drain(['event: feedback\ndata: {"content":"a"}\n\nevent: done\ndata: {}\n\n'])
    expect(events.map((e) => e.event)).toEqual(['feedback', 'done'])
  })

  it('多行 data 以换行拼接，注释行被忽略', () => {
    const events = drain([': keep-alive\nevent: question\ndata: 第一行\ndata: 第二行\n\n'])
    expect(events).toHaveLength(1)
    expect(events[0].data).toBe('第一行\n第二行')
  })

  it('空帧不产出事件（避免心跳被当作消息）', () => {
    expect(drain(['\n\n'])).toHaveLength(0)
  })
})
