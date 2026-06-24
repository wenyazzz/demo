// axios 实例封装
import axios, { type AxiosRequestConfig } from 'axios'
import { ElMessage } from 'element-plus'

// 创建 axios 实例，baseURL 指向后端 /api
const request = axios.create({
  baseURL: '/api',
  timeout: 60000
})

// 请求拦截器：预留 token 注入
request.interceptors.request.use(
  (config) => {
    // MVP 阶段无登录，预留 X-Task-Token 头部
    const token = localStorage.getItem('task_token')
    if (token) {
      config.headers['X-Task-Token'] = token
    }
    return config
  },
  (error) => Promise.reject(error)
)

// 响应拦截器：解包 ResponseWrapper，code===0 返回 data，否则报错并 reject
request.interceptors.response.use(
  (response) => {
    const res = response.data
    // 兼容非包装型响应（如纯文本报告接口），直接返回 data
    if (res === null || typeof res !== 'object' || res.code === undefined) {
      return res
    }
    // 包装型响应 {code, message, data}：code===0 返回 data
    if (res.code === 0) {
      return res.data
    }
    // 业务错误
    ElMessage.error(res.message || '请求失败')
    return Promise.reject(new Error(res.message || '请求失败'))
  },
  (error) => {
    // HTTP 层错误
    const message = error?.response?.data?.message || error.message || '网络异常'
    ElMessage.error(message)
    return Promise.reject(error)
  }
)

// 封装通用请求方法，返回解包后的 data
export function get<T>(url: string, params?: object, config?: AxiosRequestConfig): Promise<T> {
  return request.get(url, { params, ...config }) as unknown as Promise<T>
}

export function post<T>(url: string, data?: object, config?: AxiosRequestConfig): Promise<T> {
  return request.post(url, data, config) as unknown as Promise<T>
}

export function put<T>(url: string, data?: object, config?: AxiosRequestConfig): Promise<T> {
  return request.put(url, data, config) as unknown as Promise<T>
}

export default request
