"use client";

import { createContext, useCallback, useContext, useEffect } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
    getSession,
    loginUrl,
    type SessionInfo,
    type UserRole,
} from "@/lib/api/auth";
import { ApiError } from "@/lib/api/client";
import { usePolling } from "@/lib/use-polling";
import { ErrorNotice, Loading } from "@/components/shared/controls";

export interface ActiveSession {
    username: string;
    role: UserRole;
    expires_at: number | null;
}

export const SessionContext = createContext<ActiveSession>({
    username: "admin",
    role: "admin",
    expires_at: null,
});

export function useSession(): ActiveSession {
    return useContext(SessionContext);
}

function normalizeSession(session: SessionInfo): ActiveSession {
    return {
        username: session.username,
        role: session.role || "admin",
        expires_at: session.expires_at,
    };
}

export function SessionGate({ children }: { children: React.ReactNode }) {
    const router = useRouter();
    const pathname = usePathname();
    const search = useSearchParams();
    const session = usePolling("session", getSession, 60000);
    const returnToLogin = useCallback(() => {
        const query = search.toString();
        router.replace(loginUrl(pathname + (query ? `?${query}` : "")));
    }, [pathname, search, router]);
    // Basic có thể còn trong cache trình duyệt cũ; dashboard cần phiên cookie
    // để nút Đăng xuất thực sự kết thúc phiên giao diện.
    const unauthorized =
        (session.error instanceof ApiError && session.error.status === 401) ||
        (session.data !== null &&
            session.data !== undefined &&
            session.data.expires_at === null);

    useEffect(() => {
        if (unauthorized) returnToLogin();
        window.addEventListener("iot:session-expired", returnToLogin);
        return () =>
            window.removeEventListener("iot:session-expired", returnToLogin);
    }, [unauthorized, returnToLogin]);

    if (unauthorized || (!session.data && !session.error)) return <Loading />;
    if (!session.data)
        return <ErrorNotice error={session.error} retry={session.refresh} />;
    return (
        <SessionContext.Provider value={normalizeSession(session.data)}>
            {children}
        </SessionContext.Provider>
    );
}
