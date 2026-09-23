package serve

import (
	"embed"
	"io/fs"
	"net/http"
)

//go:embed assets/templates/*
var templateFS embed.FS

//go:embed assets/static/*
var staticEmbedFS embed.FS

func getTemplateBytes(name string) ([]byte, error) {
	return templateFS.ReadFile("assets/templates/" + name)
}

func getStaticFileSystem() http.FileSystem {
	sub, err := fs.Sub(staticEmbedFS, "assets/static")
	if err != nil {
		panic(err)
	}
	return http.FS(sub)
}
