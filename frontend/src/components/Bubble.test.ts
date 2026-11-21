// @vitest-environment jsdom
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import Bubble from './Bubble.vue'

describe('Bubble', () => {
  it('追问气泡带 followup 类，普通主问题不带', () => {
    const followup = mount(Bubble, {
      props: { role: 'interviewer', followup: true },
      slots: { default: '为什么这样设计？' },
    })
    const normal = mount(Bubble, {
      props: { role: 'interviewer' },
      slots: { default: '介绍一下 JVM。' },
    })

    expect(followup.classes()).toContain('bubble')
    expect(followup.classes()).toContain('followup')
    expect(normal.classes()).not.toContain('followup')
    expect(followup.text()).toContain('为什么这样设计？')
  })

  it('候选人气泡使用独立样式类并显示角色', () => {
    const wrapper = mount(Bubble, {
      props: { role: 'candidate' },
      slots: { default: '我的回答' },
    })

    expect(wrapper.classes()).toContain('candidate')
    expect(wrapper.find('.bubble-head').text()).toContain('你')
    expect(wrapper.find('.bubble-text').text()).toBe('我的回答')
  })
})
