package ops

import (
	"encoding/base64"
	"encoding/json"
	"fmt"
	"strings"
	"testing"
	"time"

	"xnlh/ops/pkg/config"
)

func TestBuildTripSQL(t *testing.T) {
	now := time.Date(2026, 9, 23, 12, 0, 0, 0, time.UTC)

	// 1. 默认原因
	sqlDefault := BuildTripSQL("", now)
	if !strings.Contains(sqlDefault, "manual_emergency_trip_by_ops") {
		t.Errorf("默认原因未填充: %s", sqlDefault)
	}
	if !strings.Contains(sqlDefault, "2026-09-23T12:00:00Z-trip") {
		t.Errorf("时间戳未格式化: %s", sqlDefault)
	}
	if !strings.Contains(sqlDefault, "breaker_control_request") {
		t.Errorf("trip 请求未生成: %s", sqlDefault)
	}

	// 2. 自定义原因与 SQL 转义
	sqlCustom := BuildTripSQL("ops didn't like risk", now)
	if !strings.Contains(sqlCustom, "ops didn''t like risk") {
		t.Errorf("单引号转义失败: %s", sqlCustom)
	}
}

func TestBuildUntripSQL(t *testing.T) {
	sql := BuildUntripSQL()
	if !strings.Contains(sql, "untrip") {
		t.Errorf("untrip 请求未生成: %s", sql)
	}
	if strings.Contains(sql, "consecutive_losses") {
		t.Errorf("untrip 不得越权清零 consecutive_losses: %s", sql)
	}
}

func TestRunControl_NoConfirm(t *testing.T) {
	cfg := &config.Config{}

	// halt 缺 confirm 应本地直接拦截返回 1 (不发起实际网络连接)
	codeHalt, err := RunControl(cfg, ControlOptions{Action: ActionHalt, Confirm: false})
	if codeHalt != 1 || err != nil {
		t.Errorf("期望无 confirm 返回 1 且 err=nil, 得到: code=%d, err=%v", codeHalt, err)
	}

	codeTrip, err := RunControl(cfg, ControlOptions{Action: ActionTrip, Confirm: false})
	if codeTrip != 1 || err != nil {
		t.Errorf("期望无 confirm 返回 1 且 err=nil, 得到: code=%d, err=%v", codeTrip, err)
	}

	codeUntrip, err := RunControl(cfg, ControlOptions{Action: ActionUntrip, Confirm: false})
	if codeUntrip != 1 || err != nil {
		t.Errorf("期望无 confirm 返回 1 且 err=nil, 得到: code=%d, err=%v", codeUntrip, err)
	}
}

type fakeControlRunner struct {
	writeErr error
	ackErr   error
	adopt    bool
	id       string
}

func (f *fakeControlRunner) RunSSH(command string) (string, error) {
	if strings.Contains(command, "base64 -d") {
		encoded := strings.Split(command, "\"")[1]
		payload, _ := base64.StdEncoding.DecodeString(encoded)
		sql := string(payload)
		start := strings.Index(sql, "VALUES ('breaker_control_request', '") + len("VALUES ('breaker_control_request', '")
		end := strings.LastIndex(sql, "'); COMMIT;")
		var request map[string]string
		_ = json.Unmarshal([]byte(strings.ReplaceAll(sql[start:end], "''", "'")), &request)
		f.id = request["id"]
		return "", f.writeErr
	}
	if f.adopt {
		return f.id, f.ackErr
	}
	return "old-ack", f.ackErr
}

type haltRunner struct {
	out string
	err error
	cmd string
}

func (r *haltRunner) RunSSH(command string) (string, error) {
	r.cmd = command
	return r.out, r.err
}

func TestHaltOnlyReportsSuccessWhenTheEngineIsReallyStopped(t *testing.T) {
	for _, tc := range []struct {
		out  string
		want int
	}{{"inactive\n", 0}, {"failed\n", 0}, {"active\n", 1}, {"", 1}, {"deactivating\n", 1}} {
		r := &haltRunner{out: tc.out}
		code, err := executeHalt(r)
		if code != tc.want || (tc.want != 0) != (err != nil) {
			t.Fatalf("%q: code=%d err=%v", tc.out, code, err)
		}
		if strings.Contains(r.cmd, "&&") {
			t.Fatal("a failed stop must not skip the state check")
		}
	}
}

type lateAckRunner struct {
	fakeControlRunner
	reads, adoptAfter int
}

func (r *lateAckRunner) RunSSH(command string) (string, error) {
	if strings.Contains(command, "base64") {
		return r.fakeControlRunner.RunSSH(command)
	}
	r.reads++
	if r.reads >= r.adoptAfter {
		return r.id, nil
	}
	return "old-ack", nil
}

func TestControlRequestWaitsForTheEngineToAdopt(t *testing.T) {
	ackPollGap = time.Millisecond
	r := &lateAckRunner{adoptAfter: 3}
	if code, err := submitBreakerRequest(r, "untrip", ""); code != 0 || err != nil {
		t.Fatalf("code=%d err=%v", code, err)
	}
	if r.reads != 3 {
		t.Fatalf("reads=%d", r.reads)
	}
}

func TestControlRequestAdoptionIsNotAssumed(t *testing.T) {
	ackPollGap = time.Millisecond
	for _, tc := range []struct {
		adopt bool
		want  int
	}{{false, 2}, {true, 0}} {
		f := &fakeControlRunner{adopt: tc.adopt}
		code, err := submitBreakerRequest(f, "trip", "ops didn't like risk")
		if err != nil || code != tc.want {
			t.Fatalf("code=%d err=%v", code, err)
		}
	}
	f := &fakeControlRunner{writeErr: fmt.Errorf("write failed")}
	if code, err := submitBreakerRequest(f, "untrip", ""); code != 1 || err == nil {
		t.Fatal("write failure must be an error")
	}
}

func TestResumeReviewNeedsReasonBeforeAnythingElse(t *testing.T) {
	code, err := RunControl(&config.Config{}, ControlOptions{Action: ActionResumeReview, Confirm: true, Reason: "   "})
	if code != 2 || err == nil {
		t.Fatalf("empty reason must be refused locally, got code=%d err=%v", code, err)
	}
	if code, err := RunControl(&config.Config{}, ControlOptions{Action: ActionResumeReview, Reason: "复盘完成"}); code != 1 || err != nil {
		t.Fatalf("without --confirm nothing is sent, got code=%d err=%v", code, err)
	}
}

func TestResumeReviewRequestCarriesTheReason(t *testing.T) {
	sql, id := buildBreakerRequestSQL("resume_review", "复盘 ok's", time.Now())
	if !strings.Contains(sql, "resume_review") || !strings.Contains(sql, "复盘 ok''s") || !strings.HasSuffix(id, "resume_review") {
		t.Fatalf("unexpected request: %s", sql)
	}
}
