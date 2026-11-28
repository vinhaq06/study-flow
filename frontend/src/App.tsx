import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowDownAZ,
  ArrowLeft,
  BarChart3,
  BookOpen,
  CalendarClock,
  Check,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Download,
  Eye,
  FileText,
  Flame,
  GraduationCap,
  Loader2,
  LogOut,
  MessageSquare,
  Moon,
  Pencil,
  Play,
  Plus,
  Search,
  Shuffle,
  Sparkles,
  Sun,
  Trash2,
  Upload,
  User,
  X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Progress } from "@/components/ui/progress";
import { Separator } from "@/components/ui/separator";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { MathText } from "@/components/MathText";
import { api, downloadAuthFile, getToken, jsonPost, jsonPut, setToken } from "@/lib/api";

type Screen =
  | { name: "home" }
  | { name: "exams" }
  | { name: "deck"; deckId: number }
  | { name: "study"; deckId: number | null; title: string };

interface UserInfo {
  id: number;
  username: string;
}

interface DeckItem {
  id: number;
  name: string;
  exam_id: number | null;
  exam_name: string | null;
  label: string;
  card_count: number;
  due_count: number;
}

interface CardItem {
  id: number;
  deck_id: number;
  front: string;
  back: string;
  image_path: string | null;
  next_intervals?: Record<string, number>;
}

interface PdfJob {
  status: "extracting" | "ready" | "empty";
  deckId: number;
  deckName: string;
  filename: string;
  cards: any[];
  error?: string;
}

interface QuoteData {
  text: string;
  author?: string;
}

interface ToastItem {
  id: number;
  text: string;
  leaving?: boolean;
}

function QuoteFooter({ quote, className = "pt-6" }: { quote?: QuoteData | null; className?: string }) {
  if (!quote?.text) return null;
  return (
    <p className={`text-center text-xs text-muted-foreground/90 italic select-none ${className}`}>
      “{quote.text}” {quote.author ? <span className="not-italic">— {quote.author}</span> : ""}
    </p>
  );
}

export default function App() {
  const [user, setUser] = useState<UserInfo | null>(null);
  const [authChecking, setAuthChecking] = useState(true);

  const [screen, setScreen] = useState<Screen>({ name: "home" });
  const [dark, setDark] = useState(false);
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const [statsOpen, setStatsOpen] = useState(false);

  const [dashboard, setDashboard] = useState<any>(null);
  const [decks, setDecks] = useState<DeckItem[]>([]);

  const [pdfJob, setPdfJob] = useState<PdfJob | null>(null);
  const [reopenPdfTrigger, setReopenPdfTrigger] = useState(0);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
  }, [dark]);

  useEffect(() => {
    const onUnauth = () => {
      setUser(null);
      setDashboard(null);
      setDecks([]);
      setScreen({ name: "home" });
    };
    window.addEventListener("studyflow:unauthorized", onUnauth);
    return () => window.removeEventListener("studyflow:unauthorized", onUnauth);
  }, []);

  useEffect(() => {
    const token = getToken();
    if (!token) {
      setAuthChecking(false);
      return;
    }
    api<{ user: UserInfo }>("/api/auth/me")
      .then((res) => setUser(res.user))
      .catch(() => setToken(null))
      .finally(() => setAuthChecking(false));
  }, []);

  const dismissToast = useCallback((id: number) => {
    setToasts((prev) => prev.map((t) => (t.id === id ? { ...t, leaving: true } : t)));
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 250);
  }, []);

  const notify = useCallback(
    (msg: string) => {
      const id = Date.now() + Math.random();
      setToasts((prev) => [...prev, { id, text: msg }].slice(-3));
      setTimeout(() => {
        dismissToast(id);
      }, 3000);
    },
    [dismissToast]
  );

  const pdfAbortRef = useRef<AbortController | null>(null);

  const cancelPdfExtract = useCallback(
    (showToast = true) => {
      if (pdfAbortRef.current) {
        pdfAbortRef.current.abort();
        pdfAbortRef.current = null;
      }
      setPdfJob(null);
      if (showToast) notify("Đã hủy trích xuất PDF.");
    },
    [notify]
  );

  const refreshAll = useCallback(async () => {
    if (!getToken()) return;
    const [dash, deckList] = await Promise.all([
      api<any>("/api/dashboard"),
      api<DeckItem[]>("/api/decks"),
    ]);
    setDashboard(dash);
    setDecks(deckList);
  }, []);

  useEffect(() => {
    if (user) {
      refreshAll();
    }
  }, [user, refreshAll]);

  const handleLogout = () => {
    setToken(null);
    setUser(null);
    setDashboard(null);
    setDecks([]);
    setPdfJob(null);
    setScreen({ name: "home" });
  };

  const startBackgroundPdfExtract = useCallback(
    async (params: {
      deckId: number;
      deckName: string;
      pdfId: string;
      filename: string;
      pages: any[];
      language?: string;
    }) => {
      pdfAbortRef.current?.abort();
      const controller = new AbortController();
      pdfAbortRef.current = controller;

      setPdfJob({
        status: "extracting",
        deckId: params.deckId,
        deckName: params.deckName,
        filename: params.filename,
        cards: [],
      });

      try {
        const res = await api<any>("/api/pdf/generate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          signal: controller.signal,
          body: JSON.stringify({
            pdf_id: params.pdfId,
            language: params.language ?? "vi_en",
            pages: params.pages.map((p) => ({
              number: p.number,
              page_type: p.page_type,
              selected: p.selected,
            })),
          }),
        });
        const cards = res.cards ?? [];
        const errMsg = res.errors?.[0];

        if (cards.length === 0) {
          setPdfJob({
            status: "empty",
            deckId: params.deckId,
            deckName: params.deckName,
            filename: params.filename,
            cards: [],
            error: errMsg || "Không tạo được thẻ nào (kiểm tra lại trang đã chọn hoặc API key).",
          });
          return;
        }

        if (errMsg) notify(errMsg);
        setPdfJob({
          status: "ready",
          deckId: params.deckId,
          deckName: params.deckName,
          filename: params.filename,
          cards,
        });
      } catch (e: any) {
        if (e?.name === "AbortError") return;
        notify(e.message || "Lỗi khi trích xuất PDF.");
        setPdfJob(null);
      } finally {
        if (pdfAbortRef.current === controller) {
          pdfAbortRef.current = null;
        }
      }
    },
    [notify]
  );

  if (authChecking) {
    return (
      <div className="min-h-screen bg-background text-foreground flex items-center justify-center">
        <Loader2 className="h-6 w-6 animate-spin text-primary" />
      </div>
    );
  }

  if (!user) {
    return (
      <AuthScreen
        dark={dark}
        onToggleDark={() => setDark(!dark)}
        onAuthenticated={(u, token) => {
          setToken(token);
          setUser(u);
        }}
      />
    );
  }

  if (screen.name === "study") {
    return (
      <FocusStudyView
        deckId={screen.deckId}
        title={screen.title}
        quote={dashboard?.quote}
        onExit={() => {
          refreshAll();
          setScreen({ name: "home" });
        }}
      />
    );
  }

  const activeDeck =
    screen.name === "deck" ? decks.find((d) => d.id === screen.deckId) ?? null : null;

  return (
    <div className="min-h-screen bg-background text-foreground">
      {/* Top Navbar */}
      <header className="sticky top-0 z-30 border-b bg-background/80 backdrop-blur">
        <div className="max-w-5xl mx-auto px-4 sm:px-6 h-14 flex items-center justify-between gap-4">
          <button
            type="button"
            onClick={() => setScreen({ name: "home" })}
            className="flex items-center gap-2.5 font-bold text-base tracking-tight hover:opacity-80 transition-opacity"
          >
            <div className="h-8 w-8 rounded-lg bg-primary text-primary-foreground flex items-center justify-center">
              <Sparkles className="h-4 w-4" />
            </div>
            <span>StudyFlow</span>
          </button>

          <div className="flex items-center gap-1.5 sm:gap-2">
            {dashboard && (
              <Badge variant="secondary" className="hidden sm:inline-flex gap-1 py-1">
                <Flame className="h-3.5 w-3.5 text-orange-500" />
                {dashboard.stats.streak} ngày
              </Badge>
            )}
            <Button
              variant={screen.name === "exams" ? "secondary" : "ghost"}
              size="sm"
              className="gap-1.5"
              onClick={() => setScreen({ name: "exams" })}
            >
              <CalendarClock className="h-4 w-4" />
              <span className="hidden sm:inline">Lịch thi</span>
            </Button>
            <Button variant="ghost" size="sm" className="gap-1.5" onClick={() => setStatsOpen(true)}>
              <BarChart3 className="h-4 w-4" />
              <span className="hidden sm:inline">Thống kê</span>
            </Button>
            <Button variant="ghost" size="icon" onClick={() => setDark(!dark)} title="Đổi giao diện sáng/tối">
              {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </Button>
            <Separator orientation="vertical" className="h-5 mx-0.5" />
            <div className="hidden md:flex items-center gap-1.5 text-xs text-muted-foreground px-1.5">
              <User className="h-3.5 w-3.5" />
              <span className="font-medium text-foreground max-w-[100px] truncate">{user.username}</span>
            </div>
            <Button variant="ghost" size="icon" onClick={handleLogout} title="Đăng xuất">
              <LogOut className="h-4 w-4 text-muted-foreground hover:text-destructive" />
            </Button>
          </div>
        </div>
      </header>

      {/* Cụm thông báo & tiến trình chạy ngầm góc dưới bên phải */}
      <div className="fixed bottom-5 right-5 z-50 flex flex-col items-end gap-2">
        {pdfJob && (
          <div className="rounded-xl border bg-card text-card-foreground px-4 py-3 text-sm shadow-lg flex items-center gap-3 max-w-sm">
            {pdfJob.status === "extracting" ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin text-primary shrink-0" />
                <div className="min-w-0 flex-1">
                  <div className="font-medium truncate">Đang trích xuất PDF...</div>
                  <div className="text-xs text-muted-foreground truncate">
                    Bộ thẻ: {pdfJob.deckName}
                  </div>
                </div>
                <Button
                  size="sm"
                  variant="ghost"
                  className="h-7 text-xs shrink-0"
                  onClick={() => {
                    setScreen({ name: "deck", deckId: pdfJob.deckId });
                    setReopenPdfTrigger((n) => n + 1);
                  }}
                >
                  Mở
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  className="h-7 text-xs text-destructive hover:text-destructive shrink-0"
                  onClick={() => cancelPdfExtract(true)}
                >
                  Hủy
                </Button>
              </>
            ) : pdfJob.status === "empty" ? (
              <>
                <div className="h-2.5 w-2.5 rounded-full bg-amber-500 shrink-0" />
                <div className="min-w-0 flex-1">
                  <div className="font-medium text-amber-600 dark:text-amber-400 truncate">
                    Không trích xuất được thẻ nào
                  </div>
                  <div className="text-xs text-muted-foreground line-clamp-2" title={pdfJob.error}>
                    {pdfJob.error}
                  </div>
                </div>
                <Button
                  size="sm"
                  variant="outline"
                  className="h-7 text-xs shrink-0"
                  onClick={() => {
                    setScreen({ name: "deck", deckId: pdfJob.deckId });
                    setReopenPdfTrigger((n) => n + 1);
                  }}
                >
                  Thử lại
                </Button>
                <button
                  type="button"
                  onClick={() => setPdfJob(null)}
                  className="text-muted-foreground hover:text-foreground"
                  title="Đóng thông báo"
                >
                  <X className="h-4 w-4" />
                </button>
              </>
            ) : (
              <>
                <CheckCircle2 className="h-4 w-4 text-emerald-500 shrink-0" />
                <div className="min-w-0 flex-1">
                  <div className="font-medium truncate">
                    Đã tạo {pdfJob.cards.length} thẻ từ PDF
                  </div>
                  <div className="text-xs text-muted-foreground truncate">
                    Bộ thẻ: {pdfJob.deckName}
                  </div>
                </div>
                <Button
                  size="sm"
                  className="h-7 text-xs shrink-0"
                  onClick={() => {
                    setScreen({ name: "deck", deckId: pdfJob.deckId });
                    setReopenPdfTrigger((n) => n + 1);
                  }}
                >
                  Xem & lưu
                </Button>
                <button
                  type="button"
                  onClick={() => setPdfJob(null)}
                  className="text-muted-foreground hover:text-foreground"
                  title="Đóng thông báo"
                >
                  <X className="h-4 w-4" />
                </button>
              </>
            )}
          </div>
        )}

        {toasts.map((t) => (
          <div
            key={t.id}
            className={`rounded-lg border bg-primary text-primary-foreground pl-4 pr-2.5 py-2.5 text-sm font-medium shadow-lg flex items-center gap-2.5 transition-all duration-200 ease-out animate-in fade-in slide-in-from-bottom-2 ${
              t.leaving ? "opacity-0 translate-y-2 scale-95" : "opacity-100 translate-y-0 scale-100"
            }`}
          >
            <span>{t.text}</span>
            <button
              type="button"
              onClick={() => dismissToast(t.id)}
              className="opacity-70 hover:opacity-100 transition-opacity p-0.5"
              title="Đóng"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        ))}
      </div>

      <main className="max-w-5xl mx-auto px-4 sm:px-6 py-8">
        {screen.name === "home" && (
          <HomeView
            dashboard={dashboard}
            decks={decks}
            onOpenDeck={(deckId) => setScreen({ name: "deck", deckId })}
            onOpenExams={() => setScreen({ name: "exams" })}
            onStartStudy={(deckId, title) => setScreen({ name: "study", deckId, title })}
            onRefresh={refreshAll}
            notify={notify}
          />
        )}

        {screen.name === "exams" && (
          <ExamsView
            exams={dashboard?.exams ?? []}
            decks={decks}
            quote={dashboard?.quote}
            onBack={() => setScreen({ name: "home" })}
            onOpenDeck={(deckId) => setScreen({ name: "deck", deckId })}
            onChanged={refreshAll}
            notify={notify}
          />
        )}

        {screen.name === "deck" && activeDeck && (
          <DeckWorkspaceView
            deck={activeDeck}
            quote={dashboard?.quote}
            pdfJob={pdfJob}
            reopenPdfTrigger={reopenPdfTrigger}
            onStartPdfExtract={startBackgroundPdfExtract}
            onClearPdfJob={() => cancelPdfExtract(pdfJob?.status === "extracting")}
            onUpdatePdfJobCards={(cards) =>
              setPdfJob((prev) => (prev ? { ...prev, cards } : null))
            }
            onBack={() => {
              refreshAll();
              setScreen({ name: "home" });
            }}
            onStartStudy={() =>
              setScreen({ name: "study", deckId: activeDeck.id, title: activeDeck.name })
            }
            onDeleted={() => {
              refreshAll();
              setScreen({ name: "home" });
            }}
            onRefresh={refreshAll}
            notify={notify}
          />
        )}
      </main>

      <StatsDialog open={statsOpen} onOpenChange={setStatsOpen} onImported={refreshAll} notify={notify} />
    </div>
  );
}

/* ============================================================================
   MÀN HÌNH ĐĂNG NHẬP / ĐĂNG KÝ
============================================================================ */
function AuthScreen({
  dark,
  onToggleDark,
  onAuthenticated,
}: {
  dark: boolean;
  onToggleDark: () => void;
  onAuthenticated: (user: UserInfo, token: string) => void;
}) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!username.trim() || !password) return;
    setLoading(true);
    setError("");
    try {
      const endpoint = mode === "login" ? "/api/auth/login" : "/api/auth/register";
      const res = await jsonPost<{ token: string; user: UserInfo }>(endpoint, {
        username: username.trim(),
        password,
      });
      onAuthenticated(res.user, res.token);
    } catch (err: any) {
      setError(err.message || "Có lỗi xảy ra, vui lòng thử lại.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-background text-foreground flex flex-col">
      <header className="max-w-5xl w-full mx-auto px-4 sm:px-6 h-14 flex items-center justify-between">
        <div className="flex items-center gap-2.5 font-bold text-base tracking-tight">
          <div className="h-8 w-8 rounded-lg bg-primary text-primary-foreground flex items-center justify-center">
            <Sparkles className="h-4 w-4" />
          </div>
          <span>StudyFlow</span>
        </div>
        <Button variant="ghost" size="icon" onClick={onToggleDark}>
          {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
        </Button>
      </header>

      <main className="flex-1 flex items-center justify-center px-4 pb-12">
        <Card className="w-full max-w-sm shadow-sm">
          <CardHeader className="space-y-1 text-center">
            <CardTitle className="text-xl font-bold">
              {mode === "login" ? "Đăng nhập StudyFlow" : "Tạo tài khoản mới"}
            </CardTitle>
            <CardDescription>
              {mode === "login"
                ? "Đăng nhập để truy cập kho thẻ ôn tập và lịch thi riêng của bạn."
                : "Mỗi tài khoản có kho flashcard, lịch thi và tiến độ SM-2 độc lập."}
            </CardDescription>
          </CardHeader>

          <CardContent>
            <form onSubmit={handleSubmit} className="space-y-4">
              <div className="space-y-1.5">
                <label className="text-sm font-medium">Tên đăng nhập</label>
                <Input
                  autoFocus
                  placeholder="VD: vinhaq (tối thiểu 3 ký tự)"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                />
              </div>

              <div className="space-y-1.5">
                <label className="text-sm font-medium">Mật khẩu</label>
                <Input
                  type="password"
                  placeholder="Tối thiểu 4 ký tự"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
              </div>

              {error && (
                <div className="rounded-md bg-destructive/10 border border-destructive/30 px-3 py-2 text-xs text-destructive font-medium">
                  {error}
                </div>
              )}

              <Button type="submit" className="w-full" disabled={loading}>
                {loading
                  ? "Đang xử lý..."
                  : mode === "login"
                    ? "Đăng nhập"
                    : "Đăng ký & Bắt đầu học"}
              </Button>
            </form>

            <div className="mt-4 text-center text-xs text-muted-foreground">
              {mode === "login" ? (
                <>
                  Chưa có tài khoản?{" "}
                  <button
                    type="button"
                    onClick={() => {
                      setMode("register");
                      setError("");
                    }}
                    className="font-semibold text-primary hover:underline"
                  >
                    Tạo tài khoản ngay
                  </button>
                </>
              ) : (
                <>
                  Đã có tài khoản?{" "}
                  <button
                    type="button"
                    onClick={() => {
                      setMode("login");
                      setError("");
                    }}
                    className="font-semibold text-primary hover:underline"
                  >
                    Đăng nhập
                  </button>
                </>
              )}
            </div>
          </CardContent>
        </Card>
      </main>
    </div>
  );
}

/* ============================================================================
   KHU VỰC 1: TRANG CHỦ (HOME)
============================================================================ */
function HomeView({
  dashboard,
  decks,
  onOpenDeck,
  onOpenExams,
  onStartStudy,
  onRefresh,
  notify,
}: {
  dashboard: any;
  decks: DeckItem[];
  onOpenDeck: (deckId: number) => void;
  onOpenExams: () => void;
  onStartStudy: (deckId: number | null, title: string) => void;
  onRefresh: () => Promise<void>;
  notify: (msg: string) => void;
}) {
  const [createOpen, setCreateOpen] = useState(false);
  const [newName, setNewName] = useState("");
  const [newExamId, setNewExamId] = useState("");

  if (!dashboard) {
    return <div className="py-20 text-center text-sm text-muted-foreground">Đang tải dữ liệu...</div>;
  }

  const { stats, nearest_exam, exams, quote } = dashboard;

  const handleCreateDeck = async (e: FormEvent) => {
    e.preventDefault();
    if (!newName.trim()) return;
    const res = await jsonPost<{ id: number }>("/api/decks", {
      name: newName,
      exam_id: newExamId ? Number(newExamId) : null,
    });
    setNewName("");
    setNewExamId("");
    setCreateOpen(false);
    await onRefresh();
    notify("Đã tạo bộ thẻ mới.");
    onOpenDeck(res.id);
  };

  return (
    <div className="space-y-8">
      <Card className="border-primary/30 bg-gradient-to-br from-primary/5 via-background to-background">
        <CardContent className="p-6 sm:p-8 flex flex-col md:flex-row md:items-center justify-between gap-6">
          <div className="space-y-3">
            {nearest_exam ? (
              <div
                onClick={onOpenExams}
                title="Bấm để mở lịch thi"
                className="inline-flex flex-wrap items-center gap-2.5 cursor-pointer group"
              >
                <Badge
                  variant={nearest_exam.color === "red" ? "destructive" : "default"}
                  className="text-xs sm:text-sm px-3 py-1"
                >
                  Kỳ thi gần nhất: {nearest_exam.name}
                </Badge>
                <span
                  className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1 text-sm sm:text-base font-bold tabular-nums transition-colors ${
                    nearest_exam.color === "red"
                      ? "border-destructive/30 bg-destructive/10 text-destructive group-hover:bg-destructive/15"
                      : "border-primary/25 bg-primary/10 text-primary group-hover:bg-primary/15"
                  }`}
                >
                  Còn {nearest_exam.days_left} ngày {nearest_exam.hours_left} giờ
                  <span className="transition-transform group-hover:translate-x-0.5">→</span>
                </span>
              </div>
            ) : (
              <Badge variant="secondary" className="cursor-pointer" onClick={onOpenExams}>
                Mục tiêu hôm nay • + Thêm lịch thi
              </Badge>
            )}

            <h1 className="text-2xl sm:text-3xl font-bold tracking-tight">
              {stats.due_today > 0
                ? `Bạn có ${stats.due_today} thẻ cần ôn hôm nay`
                : "Bạn đã hoàn thành toàn bộ thẻ đến hạn!"}
            </h1>

            <div className="flex flex-wrap gap-4 text-sm text-muted-foreground pt-1">
              <span>
                Đã ôn hôm nay: <strong className="text-foreground">{stats.reviewed_today}</strong>
              </span>
              <span>•</span>
              <span>
                Đã thuộc:{" "}
                <strong className="text-foreground">
                  {stats.mastered_cards}/{stats.total_cards}
                </strong>
              </span>
              <span>•</span>
              <span>
                Chuỗi học: <strong className="text-foreground">{stats.streak} ngày</strong>
              </span>
            </div>
          </div>

          <div className="flex items-center gap-3 shrink-0">
            <Button
              size="lg"
              className="gap-2 px-6"
              disabled={stats.due_today === 0}
              onClick={() => onStartStudy(null, "Ôn tập tất cả đến hạn")}
            >
              <Play className="h-4 w-4 fill-current" />
              {stats.due_today > 0 ? `Học ngay (${stats.due_today})` : "Đã xong hôm nay"}
            </Button>
          </div>
        </CardContent>
      </Card>

      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-lg font-semibold tracking-tight">Bộ thẻ của bạn</h2>
            <p className="text-xs text-muted-foreground">
              Chọn một bộ thẻ để xem danh sách, tạo thẻ từ PDF hoặc hỏi AI Gia sư.
            </p>
          </div>
          <Button className="gap-1.5" onClick={() => setCreateOpen(true)}>
            <Plus className="h-4 w-4" /> Tạo bộ thẻ
          </Button>
        </div>

        {decks.length === 0 ? (
          <Card className="border-dashed py-12 text-center">
            <CardContent className="space-y-3">
              <BookOpen className="h-10 w-10 text-muted-foreground mx-auto" />
              <div className="font-medium">Chưa có bộ thẻ nào</div>
              <p className="text-sm text-muted-foreground max-w-md mx-auto">
                Tạo bộ thẻ đầu tiên để bắt đầu thêm câu hỏi thủ công hoặc trích xuất tự động từ slide PDF.
              </p>
              <Button onClick={() => setCreateOpen(true)} className="gap-1.5">
                <Plus className="h-4 w-4" /> Tạo bộ thẻ đầu tiên
              </Button>
            </CardContent>
          </Card>
        ) : (
          <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {decks.map((d) => (
              <Card
                key={d.id}
                onClick={() => onOpenDeck(d.id)}
                className="group cursor-pointer hover:border-primary/60 transition-all flex flex-col justify-between"
              >
                <CardHeader className="pb-3">
                  <div className="flex items-start justify-between gap-2">
                    <CardTitle className="text-base group-hover:text-primary transition-colors line-clamp-1">
                      {d.name}
                    </CardTitle>
                    {d.due_count > 0 && (
                      <Badge variant="default" className="shrink-0">
                        {d.due_count} cần ôn
                      </Badge>
                    )}
                  </div>
                  <CardDescription className="line-clamp-1">
                    {d.exam_name ? `Môn: ${d.exam_name}` : "Chưa gắn kỳ thi"}
                  </CardDescription>
                </CardHeader>

                <CardContent className="pt-0 flex items-center justify-between">
                  <span className="text-xs text-muted-foreground">{d.card_count} thẻ</span>
                  <Button
                    size="sm"
                    variant={d.due_count > 0 ? "secondary" : "ghost"}
                    className="gap-1.5 h-8"
                    disabled={d.due_count === 0}
                    onClick={(e) => {
                      e.stopPropagation();
                      onStartStudy(d.id, d.name);
                    }}
                  >
                    <GraduationCap className="h-3.5 w-3.5" />
                    {d.due_count > 0 ? "Học" : "Đã thuộc"}
                  </Button>
                </CardContent>
              </Card>
            ))}
          </div>
        )}
      </div>

      <QuoteFooter quote={quote} className="pt-2" />

      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Tạo bộ thẻ mới</DialogTitle>
            <DialogDescription>
              Đặt tên theo chương học hoặc chủ đề để dễ quản lý tiến độ ôn tập.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleCreateDeck} className="space-y-4 pt-2">
            <div className="space-y-1.5">
              <label className="text-sm font-medium">Tên bộ thẻ</label>
              <Input
                autoFocus
                placeholder="VD: Chương 1 - Giải tích, Từ vựng Unit 3..."
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <label className="text-sm font-medium">Gắn với kỳ thi (tùy chọn)</label>
              <select
                className="w-full h-10 rounded-md border bg-background px-3 text-sm"
                value={newExamId}
                onChange={(e) => setNewExamId(e.target.value)}
              >
                <option value="">Không gắn kỳ thi</option>
                {exams.map((ex: any) => (
                  <option key={ex.id} value={ex.id}>
                    {ex.name}
                  </option>
                ))}
              </select>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <Button type="button" variant="outline" onClick={() => setCreateOpen(false)}>
                Hủy
              </Button>
              <Button type="submit">Tạo & Mở bộ thẻ</Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}

/* ============================================================================
   TRANG LỊCH THI TOÀN MÀN HÌNH (KIỂU GOOGLE CALENDAR)
============================================================================ */
const SUBJECT_PALETTE = [
  "bg-blue-600 text-white",
  "bg-emerald-600 text-white",
  "bg-violet-600 text-white",
  "bg-amber-600 text-white",
  "bg-rose-600 text-white",
  "bg-cyan-600 text-white",
  "bg-indigo-600 text-white",
  "bg-teal-600 text-white",
  "bg-orange-600 text-white",
  "bg-fuchsia-600 text-white",
];

function getSubjectColorClass(name: string): string {
  const normalized = name.trim().toLowerCase();
  let hash = 0;
  for (let i = 0; i < normalized.length; i++) {
    hash = (hash * 31 + normalized.charCodeAt(i)) >>> 0;
  }
  return SUBJECT_PALETTE[hash % SUBJECT_PALETTE.length];
}

function ExamsView({
  exams,
  decks,
  quote,
  onBack,
  onOpenDeck,
  onChanged,
  notify,
}: {
  exams: any[];
  decks: DeckItem[];
  quote?: QuoteData | null;
  onBack: () => void;
  onOpenDeck: (deckId: number) => void;
  onChanged: () => Promise<void>;
  notify: (msg: string) => void;
}) {
  const today = new Date();
  const toDateStr = (d: Date) =>
    `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

  const [viewYear, setViewYear] = useState(today.getFullYear());
  const [viewMonth, setViewMonth] = useState(today.getMonth());
  const [selectedDate, setSelectedDate] = useState(toDateStr(today));
  const [name, setName] = useState("");
  const [time, setTime] = useState("08:00");
  const [colorMode, setColorMode] = useState<"classic" | "colorful">(() => {
    return (localStorage.getItem("studyflow_exam_color_mode") as "classic" | "colorful") || "colorful";
  });

  const updateColorMode = (mode: "classic" | "colorful") => {
    setColorMode(mode);
    localStorage.setItem("studyflow_exam_color_mode", mode);
  };

  const getBadgeStyle = (ex: any) => {
    if (ex.is_past) return "bg-muted text-muted-foreground line-through";
    if (colorMode === "colorful") return getSubjectColorClass(ex.name);
    return ex.color === "red"
      ? "bg-destructive text-destructive-foreground"
      : "bg-primary text-primary-foreground";
  };

  const examsByDate: Record<string, any[]> = {};
  for (const ex of exams) {
    const datePart = ex.exam_datetime.slice(0, 10);
    if (!examsByDate[datePart]) examsByDate[datePart] = [];
    examsByDate[datePart].push(ex);
  }

  const firstDayOfMonth = new Date(viewYear, viewMonth, 1);
  const startOffset = (firstDayOfMonth.getDay() + 6) % 7;
  const daysInMonth = new Date(viewYear, viewMonth + 1, 0).getDate();
  const totalCells = Math.ceil((startOffset + daysInMonth) / 7) * 7;

  const cells = Array.from({ length: totalCells }, (_, idx) => {
    const dayNum = idx - startOffset + 1;
    if (dayNum < 1 || dayNum > daysInMonth) return null;
    const dateObj = new Date(viewYear, viewMonth, dayNum);
    return { dayNum, dateStr: toDateStr(dateObj) };
  });

  const prevMonth = () => {
    if (viewMonth === 0) {
      setViewYear((y) => y - 1);
      setViewMonth(11);
    } else {
      setViewMonth((m) => m - 1);
    }
  };

  const nextMonth = () => {
    if (viewMonth === 11) {
      setViewYear((y) => y + 1);
      setViewMonth(0);
    } else {
      setViewMonth((m) => m + 1);
    }
  };

  const goToday = () => {
    const now = new Date();
    setViewYear(now.getFullYear());
    setViewMonth(now.getMonth());
    setSelectedDate(toDateStr(now));
  };

  const selectedExams = examsByDate[selectedDate] ?? [];
  const todayStr = toDateStr(today);

  return (
    <div className="space-y-3 -mt-3">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <Button variant="ghost" size="sm" className="-ml-2 gap-1.5 text-muted-foreground" onClick={onBack}>
            <ArrowLeft className="h-4 w-4" /> Trang chủ
          </Button>
          <Separator orientation="vertical" className="h-5" />
          <h1 className="text-xl font-bold tracking-tight">Lịch thi</h1>
        </div>
      </div>

      <Card>
        <CardContent className="p-3 flex flex-col md:flex-row md:items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-sm">
            <span className="text-muted-foreground shrink-0">Ngày chọn:</span>
            <div
              onClick={(e) => {
                const input = e.currentTarget.querySelector("input");
                if (input && "showPicker" in input) {
                  try {
                    (input as any).showPicker();
                  } catch {}
                }
              }}
              className="relative inline-flex items-center justify-between gap-2.5 h-8 px-3 rounded-md border bg-background hover:bg-muted/50 cursor-pointer select-none transition-colors"
            >
              <span className="font-semibold text-primary tracking-tight">
                {selectedDate.split("-").reverse().join("/")}
              </span>
              <CalendarClock className="h-3.5 w-3.5 text-muted-foreground shrink-0" />
              <input
                type="date"
                aria-label="Chọn ngày thi"
                className="absolute inset-0 opacity-0 w-full h-full cursor-pointer"
                value={selectedDate}
                onChange={(e) => {
                  const val = e.target.value;
                  if (!val) return;
                  setSelectedDate(val);
                  const [y, m] = val.split("-").map(Number);
                  if (y && m) {
                    setViewYear(y);
                    setViewMonth(m - 1);
                  }
                }}
              />
            </div>
          </div>

          <form
            onSubmit={async (e) => {
              e.preventDefault();
              if (!name.trim()) return;
              await jsonPost("/api/exams", {
                name: name.trim(),
                exam_datetime: `${selectedDate}T${time || "08:00"}`,
              });
              setName("");
              await onChanged();
              notify(`Đã thêm lịch thi vào ngày ${selectedDate.split("-").reverse().join("/")}.`);
            }}
            className="flex flex-wrap sm:flex-nowrap items-center gap-2 flex-1 md:max-w-lg"
          >
            <Input
              placeholder="Nhập tên môn thi (VD: Giải tích 2)..."
              className="h-8 text-sm flex-1"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
            <Input
              type="time"
              className="h-8 text-sm w-[130px]"
              value={time}
              onChange={(e) => setTime(e.target.value)}
            />
            <Button type="submit" size="sm" className="gap-1 shrink-0 h-8">
              <Plus className="h-3.5 w-3.5" /> Thêm vào lịch
            </Button>
          </form>
        </CardContent>

        {selectedExams.length > 0 && (
          <div className="px-3 pb-2.5 pt-2 border-t flex flex-wrap items-center gap-2">
            <span className="text-xs text-muted-foreground">Trong ngày:</span>
            {selectedExams.map((ex) => {
              const linkedDeck =
                decks.find((d) => d.exam_id === ex.id) ??
                decks.find((d) => d.name.trim().toLowerCase() === ex.name.trim().toLowerCase());

              return (
                <div
                  key={ex.id}
                  onClick={() => {
                    if (linkedDeck) {
                      onOpenDeck(linkedDeck.id);
                    } else {
                      notify(`Chưa có bộ thẻ nào gắn với môn "${ex.name}". Hãy tạo bộ thẻ ở Trang chủ nhé!`);
                    }
                  }}
                  title={linkedDeck ? `Mở bộ thẻ: ${linkedDeck.name}` : "Chưa gắn bộ thẻ"}
                  className="flex items-center gap-1.5 bg-muted/60 hover:bg-primary/10 hover:border-primary/50 cursor-pointer transition-colors border rounded-md px-2 py-0.5 text-xs"
                >
                  <span className="font-semibold text-primary">{ex.exam_datetime.slice(11, 16)}</span>
                  <span className="font-medium">{ex.name}</span>
                  <Badge variant="outline" className="text-[10px] px-1.5 py-0">
                    {ex.is_past ? "Đã thi" : `Còn ${ex.days_left}d ${ex.hours_left}h`}
                  </Badge>
                  <button
                    type="button"
                    onClick={async (e) => {
                      e.stopPropagation();
                      await api(`/api/exams/${ex.id}`, { method: "DELETE" });
                      await onChanged();
                      notify("Đã xóa môn thi.");
                    }}
                    className="text-muted-foreground hover:text-destructive ml-0.5"
                    title="Xóa môn thi"
                  >
                    <Trash2 className="h-3 w-3" />
                  </button>
                </div>
              );
            })}
          </div>
        )}
      </Card>

      <div className="border rounded-xl overflow-hidden bg-card shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 border-b bg-muted/30">
          <Button type="button" variant="outline" size="sm" className="h-7 text-xs" onClick={goToday}>
            Hôm nay
          </Button>

          <div className="flex items-center gap-1">
            <Button type="button" variant="ghost" size="icon" className="h-7 w-7" onClick={prevMonth}>
              <ChevronLeft className="h-4 w-4" />
            </Button>
            <span className="min-w-[130px] text-center font-semibold text-sm">
              Tháng {viewMonth + 1} / {viewYear}
            </span>
            <Button type="button" variant="ghost" size="icon" className="h-7 w-7" onClick={nextMonth}>
              <ChevronRight className="h-4 w-4" />
            </Button>
          </div>

          <label className="inline-flex items-center gap-2 cursor-pointer select-none">
            <span className="text-xs font-medium text-muted-foreground">Đa sắc</span>
            <button
              type="button"
              role="switch"
              aria-checked={colorMode === "colorful"}
              onClick={() => updateColorMode(colorMode === "colorful" ? "classic" : "colorful")}
              className={`relative inline-flex h-5 w-9 shrink-0 items-center rounded-full transition-colors ${
                colorMode === "colorful" ? "bg-primary" : "bg-muted-foreground/30"
              }`}
            >
              <span
                className={`inline-block h-3.5 w-3.5 transform rounded-full bg-background shadow transition-transform ${
                  colorMode === "colorful" ? "translate-x-4.5" : "translate-x-1"
                }`}
              />
            </button>
          </label>
        </div>

        <div className="grid grid-cols-7 bg-muted/60 border-b text-center text-xs font-semibold text-muted-foreground py-1.5">
          {["Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ nhật"].map((d) => (
            <div key={d}>{d}</div>
          ))}
        </div>

        <div className="grid grid-cols-7 divide-x divide-y">
          {cells.map((cell, idx) => {
            if (!cell) {
              return <div key={idx} className="h-[74px] bg-muted/20" />;
            }
            const dayExams = examsByDate[cell.dateStr] ?? [];
            const isSelected = cell.dateStr === selectedDate;
            const isToday = cell.dateStr === todayStr;

            return (
              <div
                key={cell.dateStr}
                onClick={() => setSelectedDate(cell.dateStr)}
                className={`h-[74px] p-1.5 cursor-pointer transition-colors flex flex-col gap-1 overflow-hidden ${
                  isSelected
                    ? "bg-primary/10 ring-2 ring-inset ring-primary"
                    : "hover:bg-muted/40"
                }`}
              >
                <div className="flex items-center justify-between shrink-0">
                  <span
                    className={`text-xs font-medium h-5 w-5 rounded-full flex items-center justify-center ${
                      isToday
                        ? "bg-primary text-primary-foreground font-bold"
                        : "text-foreground"
                    }`}
                  >
                    {cell.dayNum}
                  </span>
                  {isSelected && <Plus className="h-3 w-3 text-primary opacity-75" />}
                </div>

                <div className="space-y-0.5 overflow-y-auto">
                  {dayExams.map((ex) => (
                    <div
                      key={ex.id}
                      title={`${ex.exam_datetime.slice(11, 16)} - ${ex.name}`}
                      className={`text-[11px] leading-tight px-1.5 py-0.5 rounded truncate font-medium ${getBadgeStyle(ex)}`}
                    >
                      {ex.exam_datetime.slice(11, 16)} {ex.name}
                    </div>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      <QuoteFooter quote={quote} className="pt-2" />
    </div>
  );
}

/* ============================================================================
   KHU VỰC 2: KHÔNG GIAN CHI TIẾT BỘ THẺ (ALL-IN-ONE WORKSPACE)
============================================================================ */
function DeckWorkspaceView({
  deck,
  quote,
  pdfJob,
  reopenPdfTrigger,
  onStartPdfExtract,
  onClearPdfJob,
  onUpdatePdfJobCards,
  onBack,
  onStartStudy,
  onDeleted,
  onRefresh,
  notify,
}: {
  deck: DeckItem;
  quote?: QuoteData | null;
  pdfJob: PdfJob | null;
  reopenPdfTrigger: number;
  onStartPdfExtract: (params: {
    deckId: number;
    deckName: string;
    pdfId: string;
    filename: string;
    pages: any[];
    language?: string;
  }) => Promise<void>;
  onClearPdfJob: () => void;
  onUpdatePdfJobCards: (cards: any[]) => void;
  onBack: () => void;
  onStartStudy: () => void;
  onDeleted: () => void;
  onRefresh: () => Promise<void>;
  notify: (msg: string) => void;
}) {
  const [cards, setCards] = useState<CardItem[]>([]);
  const [search, setSearch] = useState("");
  const [activePdfId, setActivePdfId] = useState<string | null>(null);
  const [activePdfName, setActivePdfName] = useState<string | null>(null);

  const [addOpen, setAddOpen] = useState(false);
  const [pdfOpen, setPdfOpen] = useState(false);
  const [editingCard, setEditingCard] = useState<CardItem | null>(null);

  const [front, setFront] = useState("");
  const [back, setBack] = useState("");

  const [renaming, setRenaming] = useState(false);
  const [deckNameInput, setDeckNameInput] = useState(deck.name);

  useEffect(() => {
    setDeckNameInput(deck.name);
    setRenaming(false);
  }, [deck.id, deck.name]);

  const handleRenameDeck = async () => {
    const trimmed = deckNameInput.trim();
    if (!trimmed || trimmed === deck.name) {
      setDeckNameInput(deck.name);
      setRenaming(false);
      return;
    }
    try {
      await jsonPut(`/api/decks/${deck.id}`, {
        name: trimmed,
        exam_id: deck.exam_id,
      });
      setRenaming(false);
      await onRefresh();
      notify("Đã đổi tên bộ thẻ.");
    } catch (err: any) {
      notify(err.message || "Không thể đổi tên bộ thẻ.");
    }
  };

  useEffect(() => {
    if (reopenPdfTrigger > 0 && pdfJob && pdfJob.deckId === deck.id) {
      setPdfOpen(true);
    }
  }, [reopenPdfTrigger, pdfJob, deck.id]);

  const loadCards = useCallback(async () => {
    const list = await api<CardItem[]>(`/api/decks/${deck.id}/cards`);
    setCards(list);
  }, [deck.id]);

  useEffect(() => {
    loadCards();
  }, [loadCards]);

  const filteredCards = cards.filter(
    (c) =>
      c.front.toLowerCase().includes(search.toLowerCase()) ||
      c.back.toLowerCase().includes(search.toLowerCase())
  );

  const openQuickAdd = (prefillFront = "", prefillBack = "") => {
    setFront(prefillFront);
    setBack(prefillBack);
    setAddOpen(true);
  };

  const deckJob = pdfJob && pdfJob.deckId === deck.id ? pdfJob : null;

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="space-y-1">
          <Button variant="ghost" size="sm" className="-ml-2.5 gap-1.5 text-muted-foreground" onClick={onBack}>
            <ArrowLeft className="h-4 w-4" /> Tất cả bộ thẻ
          </Button>
          <div className="flex flex-wrap items-center gap-2.5">
            {renaming ? (
              <div className="flex items-center gap-1.5">
                <Input
                  autoFocus
                  className="h-9 text-lg font-bold w-64 sm:w-80"
                  value={deckNameInput}
                  onChange={(e) => setDeckNameInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      handleRenameDeck();
                    } else if (e.key === "Escape") {
                      setDeckNameInput(deck.name);
                      setRenaming(false);
                    }
                  }}
                />
                <Button
                  type="button"
                  size="icon"
                  variant="default"
                  className="h-8 w-8 shrink-0"
                  title="Lưu tên mới"
                  onClick={handleRenameDeck}
                >
                  <Check className="h-4 w-4" />
                </Button>
                <Button
                  type="button"
                  size="icon"
                  variant="ghost"
                  className="h-8 w-8 shrink-0"
                  title="Hủy"
                  onClick={() => {
                    setDeckNameInput(deck.name);
                    setRenaming(false);
                  }}
                >
                  <X className="h-4 w-4" />
                </Button>
              </div>
            ) : (
              <div className="flex items-center gap-1.5">
                <h1 className="text-2xl font-bold tracking-tight">{deck.name}</h1>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  className="h-7 w-7 text-muted-foreground hover:text-foreground"
                  title="Đổi tên bộ thẻ"
                  onClick={() => {
                    setDeckNameInput(deck.name);
                    setRenaming(true);
                  }}
                >
                  <Pencil className="h-3.5 w-3.5" />
                </Button>
              </div>
            )}
            {deck.exam_name && <Badge variant="secondary">{deck.exam_name}</Badge>}
            <span className="text-sm text-muted-foreground">({cards.length} thẻ)</span>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <Button className="gap-2" disabled={deck.due_count === 0} onClick={onStartStudy}>
            <Play className="h-4 w-4 fill-current" />
            {deck.due_count > 0 ? `Học bộ này (${deck.due_count})` : "Đã ôn hết"}
          </Button>
          <Button
            variant="ghost"
            size="icon"
            title="Xóa bộ thẻ"
            onClick={async () => {
              if (!window.confirm(`Xóa bộ thẻ "${deck.name}" và toàn bộ thẻ bên trong?`)) return;
              await api(`/api/decks/${deck.id}`, { method: "DELETE" });
              notify("Đã xóa bộ thẻ.");
              onDeleted();
            }}
          >
            <Trash2 className="h-4 w-4 text-muted-foreground hover:text-destructive" />
          </Button>
        </div>
      </div>

      <Tabs defaultValue="cards" className="space-y-4">
        <TabsList>
          <TabsTrigger value="cards" className="gap-1.5">
            <BookOpen className="h-4 w-4" /> Danh sách thẻ ({cards.length})
          </TabsTrigger>
          <TabsTrigger value="tutor" className="gap-1.5">
            <MessageSquare className="h-4 w-4" /> AI Gia sư
          </TabsTrigger>
        </TabsList>

        <TabsContent value="cards" className="space-y-4">
          <div className="flex flex-col sm:flex-row gap-3 justify-between">
            <div className="relative flex-1 max-w-sm">
              <Search className="h-4 w-4 absolute left-3 top-3 text-muted-foreground" />
              <Input
                placeholder="Tìm câu hỏi hoặc đáp án..."
                className="pl-9"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>

            <div className="flex items-center gap-2">
              <Button variant="outline" className="gap-1.5" onClick={() => setPdfOpen(true)}>
                {deckJob?.status === "extracting" ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" /> Đang trích xuất PDF...
                  </>
                ) : deckJob?.status === "ready" ? (
                  <>
                    <FileText className="h-4 w-4 text-emerald-500" /> Xem {deckJob.cards.length} thẻ PDF
                  </>
                ) : (
                  <>
                    <FileText className="h-4 w-4" /> Tạo từ PDF
                  </>
                )}
              </Button>
              <Button className="gap-1.5" onClick={() => openQuickAdd()}>
                <Plus className="h-4 w-4" /> Thêm thẻ
              </Button>
            </div>
          </div>

          {filteredCards.length === 0 ? (
            <Card className="border-dashed py-12 text-center">
              <CardContent className="space-y-3">
                <p className="text-sm text-muted-foreground">
                  {cards.length === 0
                    ? "Bộ thẻ này chưa có câu hỏi nào. Hãy nhập từ file PDF hoặc thêm thủ công."
                    : "Không tìm thấy thẻ nào khớp với từ khóa."}
                </p>
                {cards.length === 0 && (
                  <div className="flex justify-center gap-2">
                    <Button variant="outline" onClick={() => setPdfOpen(true)} className="gap-1.5">
                      <FileText className="h-4 w-4" /> Tạo từ PDF
                    </Button>
                    <Button onClick={() => openQuickAdd()} className="gap-1.5">
                      <Plus className="h-4 w-4" /> Thêm thẻ thủ công
                    </Button>
                  </div>
                )}
              </CardContent>
            </Card>
          ) : (
            <div className="space-y-2.5">
              {filteredCards.map((c) => (
                <Card key={c.id} className="hover:border-border/80">
                  <CardContent className="p-4 flex items-start justify-between gap-4">
                    <div className="grid sm:grid-cols-2 gap-4 flex-1">
                      <div className="space-y-1">
                        <span className="text-[11px] uppercase tracking-wider text-muted-foreground font-medium">
                          Câu hỏi
                        </span>
                        <MathText content={c.front} className="text-sm font-medium" />
                      </div>
                      <div className="space-y-1 sm:border-l sm:pl-4">
                        <span className="text-[11px] uppercase tracking-wider text-muted-foreground font-medium">
                          Đáp án
                        </span>
                        <MathText content={c.back} className="text-sm text-muted-foreground" />
                      </div>
                    </div>

                    <div className="flex items-center gap-1 shrink-0">
                      <Button
                        variant="ghost"
                        size="icon"
                        onClick={() => {
                          setEditingCard(c);
                          setFront(c.front);
                          setBack(c.back);
                        }}
                      >
                        <Pencil className="h-4 w-4 text-muted-foreground" />
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon"
                        onClick={async () => {
                          await api(`/api/cards/${c.id}`, { method: "DELETE" });
                          await loadCards();
                          await onRefresh();
                          notify("Đã xóa thẻ.");
                        }}
                      >
                        <Trash2 className="h-4 w-4 text-muted-foreground" />
                      </Button>
                    </div>
                  </CardContent>
                </Card>
              ))}
            </div>
          )}
        </TabsContent>

        <TabsContent value="tutor">
          <IntegratedTutorTab
            deckName={deck.name}
            examName={deck.exam_name}
            pdfId={activePdfId}
            pdfName={activePdfName}
            onSaveAsCard={(answerText) => openQuickAdd("", answerText)}
            notify={notify}
          />
        </TabsContent>
      </Tabs>

      <QuoteFooter quote={quote} className="pt-2" />

      <Dialog open={addOpen} onOpenChange={setAddOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Thêm thẻ vào “{deck.name}”</DialogTitle>
            <DialogDescription>Hỗ trợ định dạng Markdown và công thức toán học $LaTeX$.</DialogDescription>
          </DialogHeader>
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              if (!front.trim() || !back.trim()) return;
              await jsonPost("/api/cards", { deck_id: deck.id, front, back });
              setFront("");
              setBack("");
              setAddOpen(false);
              await loadCards();
              await onRefresh();
              notify("Đã thêm thẻ mới.");
            }}
            className="space-y-4 pt-2"
          >
            <div className="space-y-1.5">
              <label className="text-sm font-medium">Mặt trước (Câu hỏi)</label>
              <Textarea
                rows={3}
                placeholder="Nhập câu hỏi..."
                value={front}
                onChange={(e) => setFront(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <label className="text-sm font-medium">Mặt sau (Đáp án)</label>
              <Textarea
                rows={4}
                placeholder="Nhập lời giải hoặc định nghĩa..."
                value={back}
                onChange={(e) => setBack(e.target.value)}
              />
            </div>
            <div className="flex justify-end gap-2">
              <Button type="button" variant="outline" onClick={() => setAddOpen(false)}>
                Hủy
              </Button>
              <Button type="submit">Lưu thẻ</Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>

      <Dialog open={Boolean(editingCard)} onOpenChange={(o) => !o && setEditingCard(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Chỉnh sửa thẻ</DialogTitle>
          </DialogHeader>
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              if (!editingCard || !front.trim() || !back.trim()) return;
              await jsonPut(`/api/cards/${editingCard.id}`, { front, back });
              setEditingCard(null);
              await loadCards();
              notify("Đã cập nhật thẻ.");
            }}
            className="space-y-4 pt-2"
          >
            <div className="space-y-1.5">
              <label className="text-sm font-medium">Mặt trước</label>
              <Textarea rows={3} value={front} onChange={(e) => setFront(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <label className="text-sm font-medium">Mặt sau</label>
              <Textarea rows={4} value={back} onChange={(e) => setBack(e.target.value)} />
            </div>
            <div className="flex justify-end gap-2">
              <Button type="button" variant="outline" onClick={() => setEditingCard(null)}>
                Hủy
              </Button>
              <Button type="submit">Cập nhật</Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>

      <PdfImportDialog
        open={pdfOpen}
        onOpenChange={setPdfOpen}
        deck={deck}
        job={deckJob}
        onStartExtract={onStartPdfExtract}
        onClearJob={onClearPdfJob}
        onUpdateJobCards={onUpdatePdfJobCards}
        onPdfLoaded={(id, fname) => {
          setActivePdfId(id);
          setActivePdfName(fname);
        }}
        onSaved={async () => {
          await loadCards();
          await onRefresh();
        }}
        notify={notify}
      />
    </div>
  );
}

/* ---------------- Popup Nhập từ PDF (Hỗ trợ chạy ngầm) ---------------- */
function PdfImportDialog({
  open,
  onOpenChange,
  deck,
  job,
  onStartExtract,
  onClearJob,
  onUpdateJobCards,
  onPdfLoaded,
  onSaved,
  notify,
}: {
  open: boolean;
  onOpenChange: (v: boolean) => void;
  deck: DeckItem;
  job: PdfJob | null;
  onStartExtract: (params: {
    deckId: number;
    deckName: string;
    pdfId: string;
    filename: string;
    pages: any[];
    language?: string;
  }) => Promise<void>;
  onClearJob: () => void;
  onUpdateJobCards: (cards: any[]) => void;
  onPdfLoaded: (pdfId: string, filename: string) => void;
  onSaved: () => Promise<void>;
  notify: (msg: string) => void;
}) {
  const [pdfData, setPdfData] = useState<any>(null);
  const [pages, setPages] = useState<any[]>([]);
  const [uploading, setUploading] = useState(false);
  const [language, setLanguage] = useState("vi_en");

  const isExtracting = job?.status === "extracting";
  const generated = job?.status === "ready" ? job.cards : [];

  const handleUpload = async (file: File) => {
    setUploading(true);
    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await api<any>("/api/pdf/analyze", { method: "POST", body: fd });
      setPdfData(res);
      setPages(res.pages);
      onClearJob();
      onPdfLoaded(res.pdf_id, res.filename);
    } catch (e: any) {
      notify(e.message);
    } finally {
      setUploading(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-4xl w-[95vw] max-h-[88vh] overflow-y-auto overflow-x-hidden">
        <DialogHeader className="min-w-0">
          <DialogTitle>Tạo thẻ từ PDF vào “{deck.name}”</DialogTitle>
          <DialogDescription>
            Tải slide PDF lên để AI trích xuất. Bạn có thể đóng cửa sổ này lúc AI đang chạy — hệ thống sẽ báo khi xong.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-4 pt-2 min-w-0">
          <Input
            type="file"
            accept=".pdf"
            disabled={uploading || isExtracting}
            className="h-11 py-1.5 cursor-pointer transition-all duration-150 hover:bg-muted/60 hover:border-primary/50 active:scale-[0.99] active:bg-primary/10 active:border-primary file:mr-3 file:px-3 file:py-1 file:rounded-md file:bg-primary/10 file:text-primary file:font-medium file:transition-all file:duration-150 hover:file:bg-primary hover:file:text-primary-foreground active:file:scale-95 active:file:bg-primary/85 file:cursor-pointer"
            onChange={(e) => e.target.files?.[0] && handleUpload(e.target.files[0])}
          />

          {isExtracting && (
            <div className="rounded-lg border bg-muted/40 p-4 flex items-center justify-between gap-3">
              <div className="flex items-center gap-3 min-w-0">
                <Loader2 className="h-5 w-5 animate-spin text-primary shrink-0" />
                <div className="min-w-0">
                  <div className="text-sm font-medium truncate">
                    AI đang trích xuất thẻ từ “{job?.filename}”...
                  </div>
                  <div className="text-xs text-muted-foreground">
                    Bạn có thể bấm X tắt hộp thoại này để làm việc khác, kết quả sẽ được giữ lại.
                  </div>
                </div>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                <Button size="sm" variant="destructive" onClick={onClearJob}>
                  Hủy
                </Button>
                <Button size="sm" variant="outline" onClick={() => onOpenChange(false)}>
                  Ẩn xuống nền
                </Button>
              </div>
            </div>
          )}

          {pdfData && !isExtracting && generated.length === 0 && (
            <div className="space-y-3 min-w-0">
              <div className="flex flex-wrap items-center justify-between gap-2 min-w-0">
                <span className="text-sm font-medium truncate min-w-0 flex-1">
                  {pdfData.filename}
                </span>
                <div className="flex items-center gap-2 shrink-0">
                  <select
                    className="h-8 rounded-md border bg-background px-2.5 text-xs font-medium"
                    value={language}
                    onChange={(e) => setLanguage(e.target.value)}
                  >
                    <option value="vi_en">Tiếng Việt + Thuật ngữ gốc</option>
                    <option value="source">Theo ngôn ngữ slide</option>
                    <option value="en">Tiếng Anh 100%</option>
                  </select>
                  <Button
                    size="sm"
                    disabled={uploading}
                    onClick={() =>
                      onStartExtract({
                        deckId: deck.id,
                        deckName: deck.name,
                        pdfId: pdfData.pdf_id,
                        filename: pdfData.filename,
                        pages,
                        language,
                      })
                    }
                  >
                    Sinh thẻ bằng AI
                  </Button>
                </div>
              </div>
              <div className="max-h-64 overflow-y-auto overflow-x-hidden space-y-1.5 border rounded-lg p-2">
                {pages.map((p, idx) => (
                  <div
                    key={p.number}
                    className="flex items-center gap-2.5 p-1.5 rounded hover:bg-muted/50 text-xs min-w-0"
                  >
                    <input
                      type="checkbox"
                      className="shrink-0"
                      checked={p.selected}
                      onChange={(e) =>
                        setPages((prev) =>
                          prev.map((x, i) => (i === idx ? { ...x, selected: e.target.checked } : x))
                        )
                      }
                    />
                    <span className="w-14 font-medium shrink-0">Trang {p.number}</span>
                    <select
                      className="h-7 rounded border bg-background px-1.5 shrink-0"
                      value={p.page_type}
                      onChange={(e) =>
                        setPages((prev) =>
                          prev.map((x, i) => (i === idx ? { ...x, page_type: e.target.value } : x))
                        )
                      }
                    >
                      {Object.entries(pdfData.page_type_labels).map(([k, v]: any) => (
                        <option key={k} value={k}>
                          {v}
                        </option>
                      ))}
                    </select>
                    <span className="text-muted-foreground truncate flex-1 min-w-0">
                      {p.text || "(Trang hình ảnh / sơ đồ)"}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {generated.length > 0 && (
            <div className="space-y-3 min-w-0">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-sm font-semibold">
                  Đã tạo {generated.length} thẻ (chỉnh sửa trước khi lưu)
                </span>
                <div className="flex gap-2 shrink-0">
                  <Button variant="outline" size="sm" onClick={onClearJob}>
                    Bỏ kết quả
                  </Button>
                  <Button
                    size="sm"
                    onClick={async () => {
                      const res = await jsonPost<any>("/api/cards/bulk", {
                        deck_id: deck.id,
                        cards: generated,
                      });
                      notify(`Đã lưu ${res.saved} thẻ (bỏ qua ${res.duplicates} thẻ trùng).`);
                      onClearJob();
                      onOpenChange(false);
                      await onSaved();
                    }}
                  >
                    Lưu vào bộ thẻ
                  </Button>
                </div>
              </div>

              <div className="space-y-2.5 max-h-80 overflow-y-auto pr-1">
                {generated.map((c, idx) => (
                  <div key={idx} className="p-3 rounded-lg border space-y-2 bg-card">
                    <div className="flex justify-between items-center">
                      <Badge variant="outline">{c.source}</Badge>
                      <Button
                        variant="ghost"
                        size="sm"
                        className="h-7 text-xs"
                        onClick={() =>
                          onUpdateJobCards(generated.filter((_: any, i: number) => i !== idx))
                        }
                      >
                        Bỏ thẻ này
                      </Button>
                    </div>
                    <Input
                      value={c.front}
                      onChange={(e) =>
                        onUpdateJobCards(
                          generated.map((x: any, i: number) =>
                            i === idx ? { ...x, front: e.target.value } : x
                          )
                        )
                      }
                    />
                    <Textarea
                      rows={2}
                      value={c.back}
                      onChange={(e) =>
                        onUpdateJobCards(
                          generated.map((x: any, i: number) =>
                            i === idx ? { ...x, back: e.target.value } : x
                          )
                        )
                      }
                    />
                    {/* Ngay dưới ô <input> của mặt trước (front) */}
                    {c.front.includes("$") && (
                      <div className="px-3 py-1.5 rounded-md bg-muted/40 border border-border/50 flex items-baseline gap-2">
                        <span className="text-xs font-medium text-muted-foreground shrink-0">Xem trước:</span>
                        <MathText content={c.front} className="text-sm" />
                      </div>
                    )}

                    {/* Ngay dưới ô <textarea> của mặt sau (back) */}
                    {c.back.includes("$") && (
                      <div className="px-3 py-1.5 rounded-md bg-muted/40 border border-border/50 flex items-baseline gap-2">
                        <span className="text-xs font-medium text-muted-foreground shrink-0">Xem trước:</span>
                        <MathText content={c.back} className="text-sm" />
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}

/* ---------------- Tab AI Gia sư gắn với Deck ---------------- */
function IntegratedTutorTab({
  deckName,
  examName,
  pdfId,
  pdfName,
  onSaveAsCard,
  notify,
}: {
  deckName: string;
  examName?: string | null;
  pdfId: string | null;
  pdfName: string | null;
  onSaveAsCard: (answerText: string) => void;
  notify: (msg: string) => void;
}) {
  const [messages, setMessages] = useState<{ role: "user" | "assistant"; content: string }[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [localPdf, setLocalPdf] = useState<{ id: string; name: string } | null>(null);
  const [uploadingPdf, setUploadingPdf] = useState(false);
  const pdfInputRef = useRef<HTMLInputElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  const activePdf = localPdf ?? (pdfId && pdfName ? { id: pdfId, name: pdfName } : null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sending]);

  const handleAttachPdf = async (file: File) => {
    setUploadingPdf(true);
    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await api<any>("/api/pdf/analyze", { method: "POST", body: fd });
      setLocalPdf({ id: res.pdf_id, name: res.filename });
      notify(`Đã đính kèm tài liệu: ${res.filename}`);
    } catch (err: any) {
      notify(err.message || "Không thể đọc file PDF.");
    } finally {
      setUploadingPdf(false);
    }
  };

  const send = async (e: FormEvent) => {
    e.preventDefault();
    if (!input.trim() || sending) return;
    const next = [...messages, { role: "user" as const, content: input }];
    setMessages(next);
    setInput("");
    setSending(true);
    try {
      const res = await jsonPost<any>("/api/tutor/chat", {
        messages: next,
        pdf_id: activePdf?.id ?? null,
      });
      setMessages([...next, { role: "assistant", content: res.reply }]);
    } catch (err: any) {
      notify(err.message);
    } finally {
      setSending(false);
    }
  };

  return (
    <Card className="h-[460px] flex flex-col">
      <CardHeader className="py-3 px-4 border-b flex flex-row items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <span>
            Chủ đề: <strong className="text-foreground">{deckName}</strong>
          </span>
          {examName && (
            <>
              <span>•</span>
              <span>
                Môn: <strong className="text-foreground">{examName}</strong>
              </span>
            </>
          )}
          {activePdf ? (
            <Badge variant="secondary" className="gap-1">
              PDF: {activePdf.name}
              {localPdf && (
                <button
                  type="button"
                  onClick={() => setLocalPdf(null)}
                  className="ml-1 hover:text-destructive"
                  title="Gỡ PDF"
                >
                  <X className="h-3 w-3" />
                </button>
              )}
            </Badge>
          ) : (
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="h-6 text-[11px] gap-1 px-2"
              disabled={uploadingPdf}
              onClick={() => pdfInputRef.current?.click()}
            >
              <FileText className="h-3 w-3" />
              {uploadingPdf ? "Đang tải..." : "Đính kèm PDF"}
            </Button>
          )}
          <input
            ref={pdfInputRef}
            type="file"
            accept=".pdf"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) handleAttachPdf(f);
              e.target.value = "";
            }}
          />
        </div>
        {messages.length > 0 && (
          <Button variant="ghost" size="sm" className="h-7 text-xs shrink-0" onClick={() => setMessages([])}>
            Xóa đoạn chat
          </Button>
        )}
      </CardHeader>

      <CardContent className="flex-1 overflow-y-auto p-4 space-y-4">
        {messages.length === 0 && !sending && (
          <div className="text-center text-sm text-muted-foreground pt-20 space-y-1">
            <p className="font-medium text-foreground">Hỏi đáp nhanh cùng AI Gia sư</p>
            <p>
              {activePdf
                ? `AI sẽ trả lời bám sát nội dung trong "${activePdf.name}".`
                : `Đính kèm file PDF ở góc trên để AI trả lời đúng trọng tâm tài liệu của bạn.`}
            </p>
          </div>
        )}
        {messages.map((m, i) => (
          <div key={i} className={`flex flex-col ${m.role === "user" ? "items-end" : "items-start"}`}>
            <div
              className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-sm ${
                m.role === "user" ? "bg-primary text-primary-foreground" : "bg-muted"
              }`}
            >
              <MathText content={m.content} />
            </div>
            {m.role === "assistant" && (
              <Button
                variant="ghost"
                size="sm"
                className="h-7 text-xs gap-1 mt-1 text-muted-foreground hover:text-foreground"
                onClick={() => onSaveAsCard(m.content)}
              >
                <Plus className="h-3 w-3" /> Lưu thành thẻ
              </Button>
            )}
          </div>
        ))}

        {sending && (
          <div className="flex items-start animate-in fade-in duration-150">
            <div className="rounded-2xl px-4 py-2.5 text-sm bg-muted text-muted-foreground flex items-center gap-2">
              <Loader2 className="h-3.5 w-3.5 animate-spin text-primary" />
              <span>AI đang suy nghĩ...</span>
            </div>
          </div>
        )}
        <div ref={bottomRef} />
      </CardContent>

      <form onSubmit={send} className="p-3 border-t flex gap-2">
        <Input
          placeholder={
            activePdf
              ? `Hỏi về nội dung trong ${activePdf.name}...`
              : `Đặt câu hỏi về ${deckName}...`
          }
          value={input}
          onChange={(e) => setInput(e.target.value)}
        />
        <Button type="submit" disabled={sending}>
          {sending ? "Đang gửi..." : "Gửi"}
        </Button>
      </form>
    </Card>
  );
}

/* ============================================================================
   KHU VỰC 3: PHÒNG HỌC TẬP TRUNG (FOCUS STUDY MODE)
============================================================================ */
function extractPageNum(card: CardItem): number {
  const m = `${card.back} ${card.front}`.match(/\(tr\.\s*(\d+)\)/i);
  return m ? parseInt(m[1], 10) : Number.MAX_SAFE_INTEGER;
}
function sortCardsByPage(cards: CardItem[]): CardItem[] {
  return [...cards].sort((a, b) => extractPageNum(a) - extractPageNum(b) || a.id - b.id);
}
function shuffleCards(cards: CardItem[]): CardItem[] {
  const arr = [...cards];
  for (let i = arr.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [arr[i], arr[j]] = [arr[j], arr[i]];
  }
  return arr;
}
function FocusStudyView({
  deckId,
  title,
  quote,
  onExit,
}: {
  deckId: number | null;
  title: string;
  quote?: QuoteData | null;
  onExit: () => void;
}) {
  const [queue, setQueue] = useState<CardItem[]>([]);
  const [initialTotal, setInitialTotal] = useState(0);
  const [completedUnique, setCompletedUnique] = useState(0);
  const [flipped, setFlipped] = useState(false);
  const [loading, setLoading] = useState(true);
  const [orderMode, setOrderMode] = useState<"page" | "random">("page");

  useEffect(() => {
    const q = deckId === null ? "" : `?deck_id=${deckId}`;
    api<CardItem[]>(`/api/cards/due${q}`).then((cards) => {
      setQueue(sortCardsByPage(cards));
      setInitialTotal(cards.length);
      setLoading(false);
    });
  }, [deckId]);

  const switchOrderMode = (mode: "page" | "random") => {
    setOrderMode(mode);
    setFlipped(false);
    setQueue((prev) => (mode === "page" ? sortCardsByPage(prev) : shuffleCards(prev)));
  };

  const current = queue[0];

  const handleRate = useCallback(
    async (rating: 1 | 3 | 4 | 5) => {
      if (!current) return;
      await jsonPost(`/api/cards/${current.id}/review`, { rating });
      setFlipped(false);
      if (rating !== 1) {
        setCompletedUnique((c) => c + 1);
      }
      setQueue((prev) => {
        const rest = prev.slice(1);
        return rating === 1 ? [...rest, current] : rest;
      });
    },
    [current]
  );

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.code === "Escape") {
        onExit();
        return;
      }
      if (!current) return;
      if (e.code === "Space") {
        e.preventDefault();
        setFlipped((f) => !f);
      } else if (flipped && ["Digit1", "Digit2", "Digit3", "Digit4"].includes(e.code)) {
        const map: Record<string, 1 | 3 | 4 | 5> = { Digit1: 1, Digit2: 3, Digit3: 4, Digit4: 5 };
        handleRate(map[e.code]);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [current, flipped, handleRate, onExit]);

  const progressPct = initialTotal > 0 ? Math.round((completedUnique / initialTotal) * 100) : 100;

  return (
    <div className="min-h-screen bg-background text-foreground flex flex-col">
      <header className="max-w-3xl w-full mx-auto px-4 pt-6 pb-4 flex items-center gap-4">
        <Button variant="ghost" size="icon" onClick={onExit} title="Thoát (Esc)">
          <X className="h-5 w-5" />
        </Button>
        <div className="flex-1 space-y-1.5 min-w-0">
          <div className="flex justify-between text-xs text-muted-foreground">
            <span className="font-medium text-foreground truncate">{title}</span>
            <span className="shrink-0 ml-2">
              {completedUnique} / {initialTotal} thẻ
            </span>
          </div>
          <Progress value={progressPct} className="h-2" />
        </div>
        <div className="flex items-center gap-1 rounded-lg border p-0.5 bg-muted/40 shrink-0">
          <Button
            type="button"
            variant={orderMode === "page" ? "secondary" : "ghost"}
            size="sm"
            className="h-7 px-2 text-xs gap-1"
            onClick={() => switchOrderMode("page")}
          >
            <ArrowDownAZ className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">Theo trang</span>
          </Button>
          <Button
            type="button"
            variant={orderMode === "random" ? "secondary" : "ghost"}
            size="sm"
            className="h-7 px-2 text-xs gap-1"
            onClick={() => switchOrderMode("random")}
          >
            <Shuffle className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">Ngẫu nhiên</span>
          </Button>
        </div>
      </header>

      <main className="flex-1 max-w-2xl w-full mx-auto px-4 pb-6 flex flex-col justify-center">
        {loading ? (
          <div className="text-center text-sm text-muted-foreground">Đang chuẩn bị thẻ...</div>
        ) : !current ? (
          <Card className="py-14 text-center shadow-sm">
            <CardContent className="space-y-4">
              <CheckCircle2 className="h-14 w-14 text-emerald-500 mx-auto" />
              <h2 className="text-2xl font-bold tracking-tight">Hoàn thành phiên học!</h2>
              <p className="text-sm text-muted-foreground">
                Bạn đã ôn xong {initialTotal} thẻ. Hẹn gặp lại vào lượt nhắc tiếp theo.
              </p>
              <Button size="lg" onClick={onExit}>
                Quay về trang chủ
              </Button>
            </CardContent>
          </Card>
        ) : (
          <div className="space-y-6">
            <Card
              onClick={() => !flipped && setFlipped(true)}
              className={`min-h-[340px] flex flex-col justify-between shadow-sm transition-all ${
                !flipped ? "cursor-pointer hover:border-primary/50" : ""
              }`}
            >
              <CardContent className="p-6 sm:p-10 space-y-6">
                <div className="space-y-3">
                  <Badge variant="outline">Câu hỏi</Badge>
                  <MathText content={current.front} className="text-lg font-medium" />
                </div>

                {flipped && (
                  <>
                    <Separator />
                    <div className="space-y-3 animate-in fade-in duration-200">
                      <Badge variant="secondary">Đáp án</Badge>
                      <MathText content={current.back} className="text-base" />
                      {current.image_path && (
                        <img
                          src={current.image_path}
                          alt="Slide đối chiếu"
                          onError={(e) => {
                            e.currentTarget.style.display = "none";
                          }}
                          className="mt-4 rounded-lg border max-h-72 mx-auto"
                        />
                      )}
                    </div>
                  </>
                )}
              </CardContent>
            </Card>

            {!flipped ? (
              <Button size="lg" className="w-full h-12 gap-2" onClick={() => setFlipped(true)}>
                <Eye className="h-4 w-4" /> Hiện đáp án (Space)
              </Button>
            ) : (
              <div className="space-y-2.5">
                <div className="grid grid-cols-4 gap-2.5">
                  {[
                    {
                      r: 1 as const,
                      label: "Quên",
                      sub: "Học lại",
                      variant: "destructive" as const,
                      tip: "Chưa nhớ hoặc trả lời sai — thẻ sẽ lặp lại ngay trong phiên học này.",
                    },
                    {
                      r: 3 as const,
                      label: "Khó",
                      sub: `${current.next_intervals?.["3"] ?? 1} ngày`,
                      variant: "outline" as const,
                      tip: "Nhớ ra nhưng còn lưỡng lự — ôn lại sau mốc hiển thị và rút ngắn chu kỳ các lần sau.",
                    },
                    {
                      r: 4 as const,
                      label: "Nhớ",
                      sub: `${current.next_intervals?.["4"] ?? 1} ngày`,
                      variant: "default" as const,
                      tip: "Trả lời đúng bình thường — giữ nguyên lộ trình giãn cách tiêu chuẩn.",
                    },
                    {
                      r: 5 as const,
                      label: "Dễ",
                      sub: `${current.next_intervals?.["5"] ?? 4} ngày`,
                      variant: "secondary" as const,
                      tip: "Phản xạ đáp án ngay lập tức — giãn nhanh khoảng cách ngày ở các lần ôn tiếp theo.",
                    },
                  ].map((b, idx) => (
                    <Button
                      key={b.r}
                      variant={b.variant}
                      title={b.tip}
                      className="h-14 flex-col gap-0.5 cursor-pointer transition-transform active:scale-95"
                      onClick={() => handleRate(b.r)}
                    >
                      <span className="font-semibold">
                        {idx + 1}. {b.label}
                      </span>
                      <span className="text-[11px] opacity-80">{b.sub}</span>
                    </Button>
                  ))}
                </div>

                <p className="text-center text-[11px] text-muted-foreground">
                  Mẹo: Nhấn phím{" "}
                  <kbd className="px-1 py-0.5 rounded border bg-muted text-[10px]">1</kbd>–
                  <kbd className="px-1 py-0.5 rounded border bg-muted text-[10px]">4</kbd> để chọn nhanh • Rê chuột vào từng nút để xem chi tiết
                </p>
              </div>
            )}
          </div>
        )}
      </main>

      <footer className="max-w-2xl w-full mx-auto px-4 pb-6">
        <QuoteFooter quote={quote} className="pt-0" />
      </footer>
    </div>
  );
}

/* ============================================================================
   POPUP THỐNG KÊ & SAO LƯU
============================================================================ */
function StatsDialog({
  open,
  onOpenChange,
  onImported,
  notify,
}: {
  open: boolean;
  onOpenChange: (v: boolean) => void;
  onImported: () => Promise<void>;
  notify: (msg: string) => void;
}) {
  const [stats, setStats] = useState<any>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (open) {
      api("/api/stats").then(setStats);
    }
  }, [open]);

  const maxCnt = stats ? Math.max(1, ...stats.daily_reviews.map((d: any) => d.count)) : 1;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-2xl w-[95vw] overflow-x-hidden">
        <DialogHeader className="min-w-0">
          <DialogTitle>Nhịp độ ôn tập & Sao lưu</DialogTitle>
          <DialogDescription>
            Số lượt ôn tập trong 14 ngày gần nhất và công cụ sao lưu dữ liệu.
          </DialogDescription>
        </DialogHeader>

        {stats && (
          <div className="space-y-5 pt-2 min-w-0">
            <div className="h-40 flex items-end gap-1.5 pt-4 border rounded-lg p-3 min-w-0">
              {stats.daily_reviews.map((d: any) => (
                <div key={d.date} className="flex-1 min-w-0 flex flex-col items-center gap-1">
                  <span className="text-[10px] text-muted-foreground leading-none">
                    {d.count || ""}
                  </span>
                  <div
                    className={`w-full rounded-t transition-all ${
                      d.count > 0 ? "bg-primary" : "bg-muted-foreground/25"
                    }`}
                    style={{ height: `${Math.max(4, (d.count / maxCnt) * 96)}px` }}
                  />
                  <span className="text-[9px] text-muted-foreground truncate max-w-full">
                    {d.date}
                  </span>
                </div>
              ))}
            </div>

            <div className="flex flex-wrap gap-2 items-center justify-between border-t pt-4">
              <div className="flex flex-wrap gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="gap-1.5"
                  onClick={() =>
                    downloadAuthFile("/api/backup/export", "flashcards_backup.csv").catch((e) =>
                      notify(e.message)
                    )
                  }
                >
                  <Download className="h-3.5 w-3.5" /> Xuất CSV
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="gap-1.5"
                  onClick={() =>
                    downloadAuthFile("/api/backup/sqlite", "study.db").catch((e) =>
                      notify(e.message)
                    )
                  }
                >
                  <Download className="h-3.5 w-3.5" /> Tải study.db
                </Button>
              </div>

              <div>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  className="gap-1.5"
                  onClick={() => fileInputRef.current?.click()}
                >
                  <Upload className="h-3.5 w-3.5" /> Nhập CSV
                </Button>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".csv"
                  className="hidden"
                  onChange={async (e) => {
                    const file = e.target.files?.[0];
                    if (!file) return;
                    const fd = new FormData();
                    fd.append("file", file);
                    try {
                      const res = await api<any>("/api/backup/import", { method: "POST", body: fd });
                      notify(`Đã nhập ${res.added} thẻ (bỏ qua ${res.skipped_duplicates} trùng).`);
                      api("/api/stats").then(setStats);
                      await onImported();
                    } catch (err: any) {
                      notify(err.message);
                    }
                    e.target.value = "";
                  }}
                />
              </div>
            </div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}