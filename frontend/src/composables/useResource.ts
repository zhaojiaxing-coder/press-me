import { ref, type Ref } from 'vue'

import { ApiError } from '../api/client'

/** 只读资源加载：统一处理 loading / 错误文案 / 501 语义，避免每个视图重复写。 */
export function useResource<T>(loader: () => Promise<T>) {
  const data = ref<T | null>(null) as Ref<T | null>
  const loading = ref(false)
  const status = ref<number | null>(null)
  const error = ref<string | null>(null)
  const unsupported = ref(false)

  async function refresh(): Promise<void> {
    loading.value = true
    error.value = null
    unsupported.value = false
    status.value = null

    try {
      data.value = await loader()
    } catch (err) {
      if (err instanceof ApiError) {
        status.value = err.status
        unsupported.value = err.status === 501
        error.value = err.status === 501 ? `该能力待实现（规格已就绪）：${err.message}` : err.message
      } else {
        error.value = err instanceof Error ? err.message : String(err)
      }
    } finally {
      loading.value = false
    }
  }

  return { data, loading, status, error, unsupported, refresh }
}
