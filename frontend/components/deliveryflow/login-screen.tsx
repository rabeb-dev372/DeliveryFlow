"use client"

import { useState, type FormEvent } from "react"
import { ArrowLeft, Building2, KeyRound, Lock, Mail, UserPlus } from "lucide-react"
import { apiService, type AuthUser } from "@/services/api-service"

interface LoginScreenProps {
  onSuccess: (user: AuthUser) => void
}

export function LoginScreen({ onSuccess }: LoginScreenProps) {
  const [mode, setMode] = useState<"login" | "register" | "change">("login")
  const [companyName, setCompanyName] = useState("")
  const [username, setUsername] = useState("")
  const [oldPassword, setOldPassword] = useState("")
  const [password, setPassword] = useState("")
  const [confirmPassword, setConfirmPassword] = useState("")
  const [resetSuccess, setResetSuccess] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [successMessage, setSuccessMessage] = useState<string | null>(null)

  const switchMode = (nextMode: "login" | "register" | "change") => {
    setMode(nextMode)
    setError(null)
    setSuccessMessage(null)
    setResetSuccess(false)
    setOldPassword("")
    if (nextMode === "change") {
      setPassword("")
      setConfirmPassword("")
    }
  }

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    setError(null)
    setSuccessMessage(null)
    setLoading(true)

    try {
      const cleanUsername = username.trim()

      if (mode === "change") {
        if (!cleanUsername || !oldPassword) {
          setError("Veuillez saisir votre identifiant et votre mot de passe actuel.")
          setLoading(false)
          return
        }
        if (password.length < 8) {
          setError("Le nouveau mot de passe doit contenir au moins 8 caractères.")
          setLoading(false)
          return
        }
        if (confirmPassword && password !== confirmPassword) {
          setError("Les deux mots de passe ne correspondent pas.")
          setLoading(false)
          return
        }
        const authUser = await apiService.login(cleanUsername, oldPassword)
        await apiService.changePassword(authUser.id, oldPassword, password)
        setResetSuccess(true)
        setSuccessMessage(
          `Mot de passe mis à jour pour « ${cleanUsername} ». Vous pouvez maintenant vous connecter.`
        )
        setOldPassword("")
        setPassword("")
        setConfirmPassword("")
        return
      }

      if (mode === "register") {
        await apiService.register({
          username: cleanUsername,
          password,
          company_name: companyName.trim(),
          full_name: companyName.trim() || cleanUsername,
          role: "societe",
        })
      }
      const user = await apiService.login(cleanUsername, password)
      onSuccess(user)
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erreur d'authentification.")
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#faf8fc] px-4 py-10 text-[#1e1926]">
      <div className="w-full max-w-md rounded-2xl border border-[#e6dff0] bg-white p-7 shadow-[0_10px_30px_rgba(126,34,206,0.06)]">
        <div className="mb-6 flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-gradient-to-br from-[#9333ea] to-[#6b21a8] text-white shadow-[0_4px_12px_rgba(126,34,206,0.22)]">
            <Building2 size={22} />
          </div>
          <div>
            <p className="text-xs font-semibold tracking-wider text-[#7e22ce] uppercase">
              DeliveryFlow
            </p>
            <h1 className="text-xl font-bold text-[#1e1926]">
              {mode === "login"
                ? "Connexion"
                : mode === "register"
                  ? "Inscription société"
                  : "Changer le mot de passe"}
            </h1>
          </div>
        </div>

        {mode !== "change" ? (
          <div className="mb-5 grid grid-cols-2 gap-1.5 rounded-xl border border-[#e6dff0] bg-[#faf8fc] p-1">
            <button
              type="button"
              onClick={() => switchMode("login")}
              className={`flex items-center justify-center gap-1.5 rounded-lg py-2 text-xs font-semibold transition ${
                mode === "login"
                  ? "bg-[#7e22ce] text-white shadow-xs"
                  : "text-[#5b5368] hover:text-[#1e1926]"
              }`}
            >
              <KeyRound size={14} />
              Se connecter
            </button>
            <button
              type="button"
              onClick={() => switchMode("register")}
              className={`flex items-center justify-center gap-1.5 rounded-lg py-2 text-xs font-semibold transition ${
                mode === "register"
                  ? "bg-[#7e22ce] text-white shadow-xs"
                  : "text-[#5b5368] hover:text-[#1e1926]"
              }`}
            >
              <UserPlus size={14} />
              S&apos;inscrire
            </button>
          </div>
        ) : (
          <p className="mb-4 text-xs leading-relaxed text-[#5b5368]">
            Entrez votre identifiant, votre mot de passe actuel et votre nouveau mot de passe
            (8 caractères minimum).
          </p>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          {mode === "register" && (
            <div>
              <label className="mb-1.5 block text-xs font-semibold text-[#5b5368]">
                Nom de la société
              </label>
              <div className="relative">
                <Building2
                  size={16}
                  className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-[#a39bb2]"
                />
                <input
                  type="text"
                  required
                  value={companyName}
                  onChange={(e) => setCompanyName(e.target.value)}
                  placeholder="Nom de votre société"
                  className="w-full rounded-xl border border-[#e6dff0] bg-[#faf8fc] py-2.5 pr-3 pl-9 text-sm text-[#1e1926] placeholder:text-[#c4bbd4] outline-none transition focus:border-[#7e22ce] focus:bg-white focus:ring-4 focus:ring-[#f3e8ff]"
                />
              </div>
            </div>
          )}

          {!(mode === "change" && resetSuccess) && (
            <>
              <div>
                <label className="mb-1.5 block text-xs font-semibold text-[#5b5368]">
                  Adresse (email ou identifiant)
                </label>
                <div className="relative">
                  <Mail
                    size={16}
                    className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-[#a39bb2]"
                  />
                  <input
                    type="text"
                    required
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    placeholder={
                      mode === "change" ? "ex. crc@gmail.com ou crc" : "contact@societe.com"
                    }
                    className="w-full rounded-xl border border-[#e6dff0] bg-[#faf8fc] py-2.5 pr-3 pl-9 text-sm text-[#1e1926] placeholder:text-[#c4bbd4] outline-none transition focus:border-[#7e22ce] focus:bg-white focus:ring-4 focus:ring-[#f3e8ff]"
                  />
                </div>
              </div>

              {mode === "change" && (
                <div>
                  <label className="mb-1.5 block text-xs font-semibold text-[#5b5368]">
                    Mot de passe actuel
                  </label>
                  <div className="relative">
                    <Lock
                      size={16}
                      className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-[#a39bb2]"
                    />
                    <input
                      type="password"
                      required
                      value={oldPassword}
                      onChange={(e) => setOldPassword(e.target.value)}
                      placeholder="••••••••"
                      className="w-full rounded-xl border border-[#e6dff0] bg-[#faf8fc] py-2.5 pr-3 pl-9 text-sm text-[#1e1926] placeholder:text-[#c4bbd4] outline-none transition focus:border-[#7e22ce] focus:bg-white focus:ring-4 focus:ring-[#f3e8ff]"
                    />
                  </div>
                </div>
              )}

              <div>
                <div className="mb-1.5 flex items-center justify-between">
                  <label className="block text-xs font-semibold text-[#5b5368]">
                    {mode === "change" ? "Nouveau mot de passe" : "Mot de passe"}
                  </label>
                  {mode === "login" && (
                    <button
                      type="button"
                      onClick={() => switchMode("change")}
                      className="text-xs font-semibold text-[#7e22ce] transition hover:text-[#6b21a8] hover:underline"
                    >
                      Changer le mot de passe ?
                    </button>
                  )}
                </div>
                <div className="relative">
                  <Lock
                    size={16}
                    className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-[#a39bb2]"
                  />
                  <input
                    type="password"
                    required
                    minLength={mode === "login" ? 1 : 8}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder={mode === "login" ? "••••••••" : "Min. 8 caractères"}
                    className="w-full rounded-xl border border-[#e6dff0] bg-[#faf8fc] py-2.5 pr-3 pl-9 text-sm text-[#1e1926] placeholder:text-[#c4bbd4] outline-none transition focus:border-[#7e22ce] focus:bg-white focus:ring-4 focus:ring-[#f3e8ff]"
                  />
                </div>
              </div>

              {mode === "change" && (
                <div>
                  <label className="mb-1.5 block text-xs font-semibold text-[#5b5368]">
                    Confirmer le mot de passe <span className="font-normal text-[#a39bb2]">(optionnel)</span>
                  </label>
                  <div className="relative">
                    <Lock
                      size={16}
                      className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-[#a39bb2]"
                    />
                    <input
                      type="password"
                      minLength={8}
                      value={confirmPassword}
                      onChange={(e) => setConfirmPassword(e.target.value)}
                      placeholder="Min. 8 caractères"
                      className="w-full rounded-xl border border-[#e6dff0] bg-[#faf8fc] py-2.5 pr-3 pl-9 text-sm text-[#1e1926] placeholder:text-[#c4bbd4] outline-none transition focus:border-[#7e22ce] focus:bg-white focus:ring-4 focus:ring-[#f3e8ff]"
                    />
                  </div>
                </div>
              )}
            </>
          )}

          {error && (
            <div className="rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-700">
              {error}
            </div>
          )}

          {successMessage && (
            <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs font-medium text-emerald-700">
              {successMessage}
            </div>
          )}

          {!(mode === "change" && resetSuccess) && (
            <button
              type="submit"
              disabled={loading}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#7e22ce] px-4 py-2.5 text-sm font-semibold text-white shadow-[0_4px_12px_rgba(126,34,206,0.22)] transition hover:bg-[#6b21a8] disabled:opacity-60"
            >
              {mode === "login" ? (
                <KeyRound size={16} />
              ) : mode === "register" ? (
                <UserPlus size={16} />
              ) : (
                <Lock size={16} />
              )}
              {loading
                ? "Traitement en cours..."
                : mode === "login"
                  ? "Se connecter"
                  : mode === "register"
                    ? "S'inscrire"
                    : "Mettre à jour le mot de passe"}
            </button>
          )}

          {mode === "change" && (
            <button
              type="button"
              onClick={() => switchMode("login")}
              className="flex w-full items-center justify-center gap-2 rounded-xl border border-[#e6dff0] bg-[#faf8fc] px-4 py-2.5 text-xs font-semibold text-[#5b5368] transition hover:border-[#7e22ce] hover:text-[#7e22ce]"
            >
              <ArrowLeft size={15} />
              Retour à la connexion
            </button>
          )}
        </form>
      </div>
    </div>
  )
}