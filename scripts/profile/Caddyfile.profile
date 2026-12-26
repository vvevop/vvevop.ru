# Включается в начало route, раньше try_files и file_server сайта.
@profile path /api/profile /api/profile/* /img/avatar.jpg
reverse_proxy @profile 127.0.0.1:18475 {
	header_up -Cookie
	header_up -Authorization
}

@profileTheme {
	path /theme.css
	file {
		root /var/cache/vvevop-profile
		try_files {path}
	}
}
handle @profileTheme {
	root * /var/cache/vvevop-profile
	header Cache-Control "no-store"
	file_server
}
