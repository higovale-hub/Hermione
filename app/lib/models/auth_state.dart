class AuthState {
  final bool isAuthenticated;
  final bool isLoading;
  final String? token;
  final String? email;
  final String? error;

  const AuthState({
    this.isAuthenticated = false,
    this.isLoading = false,
    this.token,
    this.email,
    this.error,
  });

  /// Alias for backward compatibility with tests.
  String? get errorMessage => error;

  AuthState copyWith({
    bool? isAuthenticated,
    bool? isLoading,
    String? token,
    String? email,
    String? error,
  }) {
    return AuthState(
      isAuthenticated: isAuthenticated ?? this.isAuthenticated,
      isLoading: isLoading ?? this.isLoading,
      token: token ?? this.token,
      email: email ?? this.email,
      error: error,
    );
  }
}
