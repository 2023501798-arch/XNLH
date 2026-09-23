package ops

import (
	"database/sql"
	"os"
	"path/filepath"
	"testing"

	_ "modernc.org/sqlite"
)

func TestVerifySQLiteIntegrity(t *testing.T) {
	tmpDir := t.TempDir()
	dbPath := filepath.Join(tmpDir, "test_integrity.db")

	// 1. 创建合法 SQLite 数据库
	db, err := sql.Open("sqlite", dbPath)
	if err != nil {
		t.Fatalf("创建临时库失败: %v", err)
	}
	_, err = db.Exec("CREATE TABLE test (id INT PRIMARY KEY, name TEXT); INSERT INTO test VALUES (1, 'ok');")
	db.Close()
	if err != nil {
		t.Fatalf("初始化数据表失败: %v", err)
	}

	// 2. 完整性检验应通过
	if err := VerifySQLiteIntegrity(dbPath); err != nil {
		t.Errorf("期望 integrity_check 成功，实际失败: %v", err)
	}

	// 3. 损坏/伪造文件应失败
	fakePath := filepath.Join(tmpDir, "fake.db")
	if err := os.WriteFile(fakePath, []byte("this is not a valid sqlite database header"), 0644); err != nil {
		t.Fatalf("创建伪造文件失败: %v", err)
	}
	if err := VerifySQLiteIntegrity(fakePath); err == nil {
		t.Errorf("期望对伪造文件的 integrity_check 失败，实际却通过了")
	}
}

func TestCopyAndReplaceLocalFile(t *testing.T) {
	tmpDir := t.TempDir()
	src := filepath.Join(tmpDir, "source.txt")
	dst := filepath.Join(tmpDir, "dest.txt")

	if err := os.WriteFile(src, []byte("hello sync test"), 0644); err != nil {
		t.Fatalf("写入 source 失败: %v", err)
	}

	if err := copyFile(src, dst); err != nil {
		t.Fatalf("copyFile 失败: %v", err)
	}

	content, err := os.ReadFile(dst)
	if err != nil || string(content) != "hello sync test" {
		t.Fatalf("copyFile 内容不符合预期: %s", string(content))
	}

	// 测试 replace
	newSrc := filepath.Join(tmpDir, "new_source.txt")
	os.WriteFile(newSrc, []byte("replacement"), 0644)
	if err := replaceLocalFile(newSrc, dst); err != nil {
		t.Fatalf("replaceLocalFile 失败: %v", err)
	}

	newContent, _ := os.ReadFile(dst)
	if string(newContent) != "replacement" {
		t.Fatalf("替换后内容不一致: %s", string(newContent))
	}
}
