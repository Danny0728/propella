import React, { createContext, useContext, useState, useEffect, useCallback } from 'react';
import api from '../utils/api';
import { useAuth } from './AuthContext';

const ConfigContext = createContext(null);

export function ConfigProvider({ children }) {
  const { user } = useAuth();
  const [config, setConfig] = useState(null);

  const refreshConfig = useCallback(() => {
    return api.get('/api/config').then((res) => setConfig(res.data)).catch(() => {});
  }, []);

  useEffect(() => {
    if (user) refreshConfig();
    else setConfig(null);
  }, [user, refreshConfig]);

  return (
    <ConfigContext.Provider value={{ config, setConfig, refreshConfig }}>
      {children}
    </ConfigContext.Provider>
  );
}

export const useConfig = () => useContext(ConfigContext);
