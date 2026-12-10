"use client";

import Link from "next/link";
import { useCallback, useState } from "react";
import { KeyRound, Lock, Trash2, Unlock, UserPlus } from "lucide-react";
import { useSession } from "@/components/auth/session-gate";
import { ROLE_LABELS, roleLabel, type UserRole } from "@/lib/api/auth";
import {
    createUser,
    deleteUser,
    listUsers,
    updateUser,
    type UserInfo,
} from "@/lib/api/users";
import { time } from "@/lib/format";
import { useAction } from "@/lib/use-action";
import { usePolling } from "@/lib/use-polling";
import {
    ConfirmDialog,
    Empty,
    ErrorNotice,
    Loading,
    PageHeading,
} from "@/components/shared/controls";

const USERNAME_PATTERN = /^[A-Za-z0-9._-]{3,64}$/;

export function UserManagement() {
    const session = useSession();
    const isAdmin = session.role === "admin";
    const load = useCallback(
        (signal: AbortSignal) =>
            isAdmin
                ? listUsers(signal)
                : Promise.resolve({ items: [], total: 0 }),
        [isAdmin],
    );
    const poll = usePolling(`users:${isAdmin}`, load, 15000);
    const createAction = useAction();
    const manageAction = useAction();

    const [username, setUsername] = useState("");
    const [password, setPassword] = useState("");
    const [role, setRole] = useState<UserRole>("analyst");
    const [validation, setValidation] = useState("");
    const [notice, setNotice] = useState("");
    const [toDelete, setToDelete] = useState<UserInfo | null>(null);
    const [resetTarget, setResetTarget] = useState<UserInfo | null>(null);
    const [newPassword, setNewPassword] = useState("");
    const [resetError, setResetError] = useState("");

    if (!isAdmin) {
        return (
            <>
                <PageHeading
                    title="Tài khoản & phân quyền"
                    info="Tạo và quản lý tài khoản đăng nhập hệ thống."
                />
                <Empty
                    title="Chỉ Quản trị viên mới quản lý tài khoản"
                    description="Tài khoản hiện tại không có quyền truy cập mục này."
                >
                    <Link className="button primary" href="/dashboard">
                        Về trang Tổng quan
                    </Link>
                </Empty>
            </>
        );
    }

    function submitCreate(event: React.FormEvent<HTMLFormElement>) {
        event.preventDefault();
        setValidation("");
        setNotice("");
        const cleanName = username.trim();
        if (!USERNAME_PATTERN.test(cleanName)) {
            setValidation(
                "Tên đăng nhập gồm 3–64 ký tự chữ không dấu, số hoặc . _ -",
            );
            return;
        }
        if (password.length < 8) {
            setValidation("Mật khẩu cần tối thiểu 8 ký tự.");
            return;
        }
        void createAction.run(
            () => createUser({ username: cleanName, password, role }),
            (created) => {
                setUsername("");
                setPassword("");
                setRole("analyst");
                setNotice(
                    `Đã tạo tài khoản ${created.username} (${roleLabel(created.role)}).`,
                );
                poll.refresh();
            },
        );
    }

    function changeRole(user: UserInfo, nextRole: UserRole) {
        if (nextRole === user.role) return;
        setNotice("");
        void manageAction.run(
            () => updateUser(user.username, { role: nextRole }),
            (updated) => {
                setNotice(
                    `Đã cập nhật vai trò của ${updated.username} thành ${roleLabel(updated.role)}.`,
                );
                poll.refresh();
            },
        );
    }

    function toggleDisabled(user: UserInfo) {
        setNotice("");
        void manageAction.run(
            () => updateUser(user.username, { disabled: !user.disabled }),
            (updated) => {
                setNotice(
                    updated.disabled
                        ? `Đã khóa tài khoản ${updated.username}.`
                        : `Đã mở khóa tài khoản ${updated.username}.`,
                );
                poll.refresh();
            },
        );
    }

    function submitResetPassword(event: React.FormEvent<HTMLFormElement>) {
        event.preventDefault();
        if (!resetTarget) return;
        if (newPassword.length < 8) {
            setResetError("Mật khẩu mới cần tối thiểu 8 ký tự.");
            return;
        }
        setResetError("");
        setNotice("");
        const targetName = resetTarget.username;
        void manageAction.run(
            () => updateUser(targetName, { password: newPassword }),
            () => {
                setResetTarget(null);
                setNewPassword("");
                setNotice(`Đã đặt lại mật khẩu cho ${targetName}.`);
                poll.refresh();
            },
        );
    }

    function confirmDelete() {
        if (!toDelete) return;
        const targetName = toDelete.username;
        setToDelete(null);
        setNotice("");
        void manageAction.run(
            () => deleteUser(targetName),
            (result) => {
                setNotice(result.message);
                poll.refresh();
            },
        );
    }

    return (
        <>
            <PageHeading
                title="Tài khoản & phân quyền"
                info="Tạo và quản lý tài khoản đăng nhập hệ thống."
            />
            <ErrorNotice error={poll.error} retry={poll.refresh} />
            <ErrorNotice error={manageAction.error} />
            {notice && (
                <p className="notice" role="status">
                    {notice}
                </p>
            )}
            {toDelete && (
                <ConfirmDialog
                    title="Xóa tài khoản?"
                    text={`Xóa tài khoản “${toDelete.username}” (${roleLabel(toDelete.role)}). Phiên đăng nhập của tài khoản này sẽ bị thu hồi ngay.`}
                    accept="Xóa tài khoản"
                    danger
                    onConfirm={confirmDelete}
                    onCancel={() => setToDelete(null)}
                />
            )}
            <div className="users-stack">
                <section
                    className="panel users-create-panel"
                    aria-labelledby="create-user-heading"
                >
                    <div className="users-table-heading">
                        <h2 id="create-user-heading">Tạo tài khoản mới</h2>
                        {poll.data && (
                            <span className="badge">
                                {poll.data.total} tài khoản
                            </span>
                        )}
                    </div>
                    <form
                        id="create-user-form"
                        className="users-create-form"
                        onSubmit={submitCreate}
                        noValidate
                    >
                        <label className="field" htmlFor="new-username">
                            Tên đăng nhập
                            <input
                                id="new-username"
                                placeholder="analyst_01"
                                autoComplete="off"
                                spellCheck={false}
                                maxLength={64}
                                disabled={createAction.pending}
                                value={username}
                                onChange={(event) =>
                                    setUsername(event.target.value)
                                }
                            />
                        </label>
                        <label className="field" htmlFor="new-password">
                            Mật khẩu khởi tạo
                            <input
                                id="new-password"
                                type="password"
                                autoComplete="new-password"
                                placeholder="Tối thiểu 8 ký tự"
                                maxLength={128}
                                disabled={createAction.pending}
                                value={password}
                                onChange={(event) =>
                                    setPassword(event.target.value)
                                }
                            />
                        </label>
                        <label className="field" htmlFor="new-role">
                            Vai trò phân quyền
                            <select
                                id="new-role"
                                disabled={createAction.pending}
                                value={role}
                                onChange={(event) =>
                                    setRole(event.target.value as UserRole)
                                }
                            >
                                {(
                                    ["analyst", "reviewer", "admin"] as const
                                ).map((item) => (
                                    <option key={item} value={item}>
                                        {ROLE_LABELS[item]} ({item})
                                    </option>
                                ))}
                            </select>
                        </label>
                        <button
                            type="submit"
                            className="primary users-submit-btn"
                            disabled={createAction.pending}
                        >
                            <UserPlus className="icon" aria-hidden="true" />
                            {createAction.pending
                                ? "Đang tạo…"
                                : "Tạo tài khoản"}
                        </button>
                    </form>
                    {validation && (
                        <p className="notice error" role="alert">
                            {validation}
                        </p>
                    )}
                    <ErrorNotice error={createAction.error} />
                </section>

                {resetTarget && (
                    <form
                        className="panel users-reset-box"
                        onSubmit={submitResetPassword}
                    >
                        <label className="field" htmlFor="reset-password">
                            Đặt lại mật khẩu cho{" "}
                            <strong>{resetTarget.username}</strong>
                            <input
                                id="reset-password"
                                type="password"
                                autoComplete="new-password"
                                placeholder="Nhập mật khẩu mới (tối thiểu 8 ký tự)"
                                maxLength={128}
                                value={newPassword}
                                onChange={(event) =>
                                    setNewPassword(event.target.value)
                                }
                            />
                        </label>
                        {resetError && (
                            <p className="notice error" role="alert">
                                {resetError}
                            </p>
                        )}
                        <div className="actions">
                            <button
                                type="submit"
                                className="primary"
                                disabled={manageAction.pending}
                            >
                                Lưu mật khẩu mới
                            </button>
                            <button
                                type="button"
                                onClick={() => {
                                    setResetTarget(null);
                                    setNewPassword("");
                                    setResetError("");
                                }}
                            >
                                Hủy
                            </button>
                        </div>
                    </form>
                )}

                {!poll.data ? (
                    <Loading />
                ) : (
                    <div
                        className="table-wrap users-table-wrap"
                        aria-label="Danh sách tài khoản"
                    >
                        <table className="users-table">
                            <thead>
                                <tr>
                                    <th>Tài khoản</th>
                                    <th>Vai trò</th>
                                    <th>Trạng thái</th>
                                    <th>Cập nhật</th>
                                    <th className="numeric-cell">Thao tác</th>
                                </tr>
                            </thead>
                            <tbody>
                                {poll.data.items.map((user) => {
                                    const isSelf =
                                        user.username.toLowerCase() ===
                                        session.username.toLowerCase();
                                    const lockedRole =
                                        user.is_bootstrap || isSelf;
                                    return (
                                        <tr
                                            key={user.username}
                                            data-user-row={user.username}
                                        >
                                            <td>
                                                <strong>{user.username}</strong>
                                                {user.is_bootstrap && (
                                                    <div className="small muted">
                                                        Mặc định (.env)
                                                    </div>
                                                )}
                                                {!user.is_bootstrap &&
                                                    isSelf && (
                                                        <div className="small muted">
                                                            Đang đăng nhập
                                                        </div>
                                                    )}
                                            </td>
                                            <td>
                                                {lockedRole ? (
                                                    <span
                                                        className={`badge ${
                                                            user.role ===
                                                            "admin"
                                                                ? "accent"
                                                                : user.role ===
                                                                    "analyst"
                                                                  ? "success"
                                                                  : "warning"
                                                        }`}
                                                    >
                                                        {roleLabel(user.role)}
                                                    </span>
                                                ) : (
                                                    <select
                                                        aria-label={`Vai trò của ${user.username}`}
                                                        value={user.role}
                                                        disabled={
                                                            manageAction.pending
                                                        }
                                                        onChange={(event) =>
                                                            changeRole(
                                                                user,
                                                                event.target
                                                                    .value as UserRole,
                                                            )
                                                        }
                                                    >
                                                        {(
                                                            [
                                                                "admin",
                                                                "analyst",
                                                                "reviewer",
                                                            ] as const
                                                        ).map((item) => (
                                                            <option
                                                                key={item}
                                                                value={item}
                                                            >
                                                                {
                                                                    ROLE_LABELS[
                                                                        item
                                                                    ]
                                                                }
                                                            </option>
                                                        ))}
                                                    </select>
                                                )}
                                            </td>
                                            <td className="users-nowrap">
                                                <span
                                                    className={`badge ${
                                                        user.disabled
                                                            ? "danger"
                                                            : "success"
                                                    }`}
                                                >
                                                    {user.disabled
                                                        ? "Đã khóa"
                                                        : "Hoạt động"}
                                                </span>
                                            </td>
                                            <td className="users-nowrap">
                                                {time(user.updated_at)}
                                            </td>
                                            <td className="numeric-cell users-nowrap">
                                                {user.is_bootstrap ? (
                                                    <span className="small muted">
                                                        Quản lý qua BE/.env
                                                    </span>
                                                ) : (
                                                    <div className="history-actions">
                                                        <button
                                                            type="button"
                                                            className="text-button"
                                                            disabled={
                                                                manageAction.pending
                                                            }
                                                            onClick={() => {
                                                                setResetTarget(
                                                                    user,
                                                                );
                                                                setNewPassword(
                                                                    "",
                                                                );
                                                                setResetError(
                                                                    "",
                                                                );
                                                            }}
                                                        >
                                                            <KeyRound
                                                                className="icon"
                                                                aria-hidden="true"
                                                            />
                                                            Mật khẩu
                                                        </button>
                                                        {!isSelf && (
                                                            <>
                                                                <button
                                                                    type="button"
                                                                    className="text-button"
                                                                    disabled={
                                                                        manageAction.pending
                                                                    }
                                                                    onClick={() =>
                                                                        toggleDisabled(
                                                                            user,
                                                                        )
                                                                    }
                                                                >
                                                                    {user.disabled ? (
                                                                        <Unlock
                                                                            className="icon"
                                                                            aria-hidden="true"
                                                                        />
                                                                    ) : (
                                                                        <Lock
                                                                            className="icon"
                                                                            aria-hidden="true"
                                                                        />
                                                                    )}
                                                                    {user.disabled
                                                                        ? "Mở khóa"
                                                                        : "Khóa"}
                                                                </button>
                                                                <button
                                                                    type="button"
                                                                    className="text-button danger-button"
                                                                    disabled={
                                                                        manageAction.pending
                                                                    }
                                                                    onClick={() =>
                                                                        setToDelete(
                                                                            user,
                                                                        )
                                                                    }
                                                                >
                                                                    <Trash2
                                                                        className="icon"
                                                                        aria-hidden="true"
                                                                    />
                                                                    Xóa
                                                                </button>
                                                            </>
                                                        )}
                                                    </div>
                                                )}
                                            </td>
                                        </tr>
                                    );
                                })}
                            </tbody>
                        </table>
                    </div>
                )}
            </div>
        </>
    );
}
