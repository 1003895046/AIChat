import axios from 'axios';

const axiosInstance = axios.create({
  baseURL: '/api/v1',
  timeout: 10000,
});

axiosInstance.interceptors.response.use(
  (response) => response,
  (error) => {
    return Promise.reject(error);
  }
);

export default axiosInstance;