package serve

import (
	"compress/gzip"
	"context"
	"crypto/subtle"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"strings"
	"syscall"
	"time"

	"xnlh/ops/pkg/config"
)

// ServerOptions HTTP 面板服务器选项
type ServerOptions struct {
	Host              string
	Port              int
	NoAuth            bool
	ExternalStaticDir string
}

// BuildHandler 创建并装配所有的路由与中间件 (方便单测)
func BuildHandler(cfg *config.Config, opts ServerOptions) http.Handler {
	mux := http.NewServeMux()
	api := NewAPIHandler(cfg)

	// 1. 静态资源路由
	staticFS := getStaticFileSystem()
	mux.Handle("/static/", http.StripPrefix("/static/", http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		// 动态壁纸特别处理：wallpaper.mp4 严禁内嵌进二进制 (防膨胀红线)
		// 若磁盘存在外部视频文件则优先流式返回，否则由内嵌静态资源或 404 处理 (前端 poster 图保底)
		if strings.HasSuffix(r.URL.Path, "wallpaper.mp4") {
			candidates := []string{
				filepath.Join(cfg.ProjectRoot, "quant", "dashboard", "static", "video", "wallpaper.mp4"),
				"/opt/xnlh/quant/dashboard/static/video/wallpaper.mp4",
			}
			for _, c := range candidates {
				if fi, err := os.Stat(c); err == nil && !fi.IsDir() {
					http.ServeFile(w, r, c)
					return
				}
			}
		}
		http.FileServer(staticFS).ServeHTTP(w, r)
	})))

	// 2. 主页面
	mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/" {
			http.NotFound(w, r)
			return
		}
		api.HandleIndex(w, r)
	})

	// 3. 核心 API 路由
	mux.HandleFunc("/api/equity", api.HandleEquity)
	mux.HandleFunc("/api/trades", api.HandleTrades)
	mux.HandleFunc("/api/positions", api.HandlePositions)
	mux.HandleFunc("/api/signals", api.HandleSignals)
	mux.HandleFunc("/api/trade_stats", api.HandleTradeStats)
	mux.HandleFunc("/api/risk_status", api.HandleRiskStatus)
	mux.HandleFunc("/api/engine_config", api.HandleEngineConfig)
	mux.HandleFunc("/api/system_status", api.HandleSystemStatus)
	mux.HandleFunc("/api/system", api.HandleSystemStatus)
	mux.HandleFunc("/api/pool", api.HandlePool)
	mux.HandleFunc("/api/position_monitor", api.HandlePositionMonitor)
	mux.HandleFunc("/api/fast_poll", api.HandleFastPoll)
	mux.HandleFunc("/api/decisions", api.HandleDecisions)
	mux.HandleFunc("/api/orders", api.HandleOrders)
	mux.HandleFunc("/api/intents", api.HandleIntents)
	mux.HandleFunc("/api/data_status", api.HandleDataStatus)
	mux.HandleFunc("/api/price_history", api.HandlePriceHistory)
	mux.HandleFunc("/api/market_radar", api.HandleMarketRadar)
	mux.HandleFunc("/api/data_center", api.HandleDataCenter)
	mux.HandleFunc("/api/factors", api.HandleFactors)

	// 4. 包装中间件 (Gzip 压缩 + Basic Auth)
	var handler http.Handler = mux
	handler = gzipMiddleware(handler)
	handler = authMiddleware(handler, opts.NoAuth)

	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if strings.HasPrefix(r.URL.Path, "/api/") {
			w.Header().Set("Cache-Control", "no-store")
			w.Header().Set("X-Content-Type-Options", "nosniff")
		}
		handler.ServeHTTP(w, r)
	})
}

// RunServer 启动 HTTP 监控面板服务 (T-OPS-05 & T-OPS-25)
func RunServer(cfg *config.Config, opts ServerOptions) error {
	if opts.Host == "" {
		opts.Host = "127.0.0.1"
	}
	if opts.Port <= 0 {
		opts.Port = 8080
	}

	// 安全硬门禁: 严格限制公网暴露 (T-OPS-25)
	// 若监听在非本地回环地址 (非 127.0.0.1 / localhost / ::1), 必须配置 DASHBOARD_USER 和 DASHBOARD_PASS,
	// 否则拒绝启动 (fail-closed)，除非显式传入 --no-auth 声明已知风险
	isLoopback := opts.Host == "127.0.0.1" || opts.Host == "localhost" || opts.Host == "::1"
	expectedUser := os.Getenv("DASHBOARD_USER")
	expectedPass := os.Getenv("DASHBOARD_PASS")
	if !isLoopback && !opts.NoAuth && (expectedUser == "" || expectedPass == "") {
		return fmt.Errorf("安全拦截: 非本地回环监听 (%s) 必须配置 DASHBOARD_USER 和 DASHBOARD_PASS 环境变量，或显式传入 --no-auth 确认风险", opts.Host)
	}

	handler := BuildHandler(cfg, opts)

	addr := fmt.Sprintf("%s:%d", opts.Host, opts.Port)
	server := &http.Server{
		Addr:         addr,
		Handler:      handler,
		ReadTimeout:  10 * time.Second,
		WriteTimeout: 15 * time.Second,
		IdleTimeout:  60 * time.Second,
	}

	fmt.Println()
	fmt.Println("======================================================================")
	fmt.Println("  XNLH 统一极速轻量监控面板 (xnlh-ctl serve)")
	fmt.Println("======================================================================")
	fmt.Printf("  监听地址:       http://%s:%d\n", opts.Host, opts.Port)
	fmt.Printf("  数据源:         %s\n", cfg.TradingDBPath)
	if opts.NoAuth {
		fmt.Printf("  鉴权状态:       \033[33m[DISABLED (--no-auth)]\033[0m\n")
	} else {
		if expectedUser != "" {
			fmt.Printf("  鉴权状态:       \033[32m[BASIC AUTH ENABLED (User: %s)]\033[0m\n", expectedUser)
		} else {
			fmt.Printf("  鉴权状态:       \033[36m[OPEN (本地回环免密; 未设置 DASHBOARD_USER)]\033[0m\n")
		}
	}
	fmt.Println("  冷启动耗时:     < 5ms (单静态二进制，0 Python 依赖)")
	fmt.Println("  控制指令:       Ctrl+C 优雅退出")
	fmt.Println("======================================================================")
	fmt.Println()

	// 优雅退出管理
	stopCh := make(chan os.Signal, 1)
	signal.Notify(stopCh, os.Interrupt, syscall.SIGTERM)

	errCh := make(chan error, 1)
	go func() {
		if err := server.ListenAndServe(); err != nil && err != http.ErrServerClosed {
			errCh <- err
		}
	}()

	select {
	case err := <-errCh:
		return fmt.Errorf("HTTP 服务器运行异常: %w", err)
	case <-stopCh:
		fmt.Println("\n[serve] 正在优雅关闭监控服务...")
		ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer cancel()
		return server.Shutdown(ctx)
	}
}

func authMiddleware(next http.Handler, noAuth bool) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if noAuth {
			next.ServeHTTP(w, r)
			return
		}

		user := os.Getenv("DASHBOARD_USER")
		pass := os.Getenv("DASHBOARD_PASS")
		if user == "" || pass == "" {
			next.ServeHTTP(w, r)
			return
		}

		reqUser, reqPass, ok := r.BasicAuth()
		if !ok ||
			subtle.ConstantTimeCompare([]byte(reqUser), []byte(user)) != 1 ||
			subtle.ConstantTimeCompare([]byte(reqPass), []byte(pass)) != 1 {
			w.Header().Set("WWW-Authenticate", `Basic realm="XNLH Dashboard Login"`)
			http.Error(w, "Unauthorized access. Please login.", http.StatusUnauthorized)
			return
		}

		next.ServeHTTP(w, r)
	})
}

type gzipResponseWriter struct {
	io.Writer
	http.ResponseWriter
}

func (w gzipResponseWriter) Write(b []byte) (int, error) {
	return w.Writer.Write(b)
}

func gzipMiddleware(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if !strings.Contains(r.Header.Get("Accept-Encoding"), "gzip") {
			next.ServeHTTP(w, r)
			return
		}
		// 排除视频流等大二进制文件
		if strings.HasSuffix(r.URL.Path, ".mp4") {
			next.ServeHTTP(w, r)
			return
		}

		gz := gzip.NewWriter(w)
		defer gz.Close()

		w.Header().Set("Content-Encoding", "gzip")
		w.Header().Set("Vary", "Accept-Encoding")
		gzw := gzipResponseWriter{Writer: gz, ResponseWriter: w}
		next.ServeHTTP(gzw, r)
	})
}
