import { createContext, useContext, useState, useEffect, useCallback } from "react";
import { get, post, setToken } from "../api";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  const loadUser = useCallback(async () => {
    const token = localStorage.getItem("investiq_token");
    if (!token) { setLoading(false); return; }
    try {
      const data = await get("/auth/me");
      setUser(data.user);
    } catch {
      // Any rejected token (expired, revoked or malformed) is cleared locally.
      setToken(null);
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { loadUser(); }, [loadUser]);

  const applySession = (data) => {
    if (!data.token) throw new Error("Sign-in response did not include a session token");
    setToken(data.token);
    setUser(data.user);
    return data.user;
  };

  const login = async (email, password) => {
    const data = await post("/auth/login", { email, password });
    if (String(data.user?.role || "INVESTOR").toUpperCase() === "ADMIN") {
      setToken(null);
      setUser(null);
      const error = new Error("Use the Admin Login page for administrator accounts");
      error.status = 403;
      throw error;
    }
    return applySession(data);
  };

  const adminLogin = async (email, password) => {
    const data = await post("/auth/login", { email, password });
    if (String(data.user?.role || "INVESTOR").toUpperCase() !== "ADMIN") {
      setToken(null);
      setUser(null);
      const error = new Error("This account is not an administrator");
      error.status = 403;
      throw error;
    }
    return applySession(data);
  };

  // With OTP paused, registration returns a verified session immediately. The
  // OTP path remains available for deployments that explicitly re-enable it.
  const register = async (payload) => {
    const data = await post("/auth/register", payload);
    if (data.delivered === false && data.verificationRequired !== false) {
      throw new Error(data.error || "Verification email could not be delivered");
    }
    if (data.token) {
      setToken(data.token);
      setUser(data.user);
    } else {
      setToken(null);
      setUser(null);
    }
    return data;
  };

  const verifyOtp = async (email, otp) => post("/auth/verify-otp", { email, otp });
  const resendOtp = async (email) => post("/auth/resend-otp", { email });

  const clearLocalSession = useCallback(() => {
    setToken(null);
    setUser(null);
  }, []);

  // Logout keeps the original account-wide invalidation semantics.
  const logout = useCallback(async () => {
    try {
      await post("/auth/logout");
    } catch {
      // A local logout must still succeed when the server is unavailable.
    }
    clearLocalSession();
  }, [clearLocalSession]);

  const logoutCurrent = useCallback(async () => {
    try {
      await post("/auth/logout-current");
    } catch {
      // Clear the browser token even if the server cannot be reached.
    }
    clearLocalSession();
  }, [clearLocalSession]);

  const role = String(user?.role || "INVESTOR").toUpperCase();
  const isAdmin = role === "ADMIN";

  return (
    <AuthContext.Provider value={{
      user, loading, role, isAdmin, login, adminLogin, register, verifyOtp, resendOtp,
      logout, logoutAll: logout, logoutCurrent, reload: loadUser, clearLocalSession,
    }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
