import { get, remove, send } from "./client";
import type { UserRole } from "./auth";

export interface UserInfo {
    username: string;
    role: UserRole;
    disabled: boolean;
    is_bootstrap: boolean;
    created_at: string;
    updated_at: string;
}

export interface UserList {
    items: UserInfo[];
    total: number;
}

export interface UserCreatePayload {
    username: string;
    password: string;
    role: UserRole;
}

export interface UserUpdatePayload {
    role?: UserRole;
    password?: string;
    disabled?: boolean;
}

export const listUsers = (signal?: AbortSignal) =>
    get<UserList>("/api/users", signal);

export const createUser = (payload: UserCreatePayload) =>
    send<UserInfo>("/api/users", "POST", payload);

export const updateUser = (username: string, payload: UserUpdatePayload) =>
    send<UserInfo>(
        `/api/users/${encodeURIComponent(username)}`,
        "PATCH",
        payload,
    );

export const deleteUser = (username: string) =>
    remove<{ username: string; message: string }>(
        `/api/users/${encodeURIComponent(username)}`,
    );
