import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:Hermione_app/models/auth_state.dart';
import 'package:Hermione_app/providers/auth_provider.dart';
import 'package:Hermione_app/validators/credential_validator.dart';

/// LoginScreen com formulário de login/registro, validação inline via
/// CredentialValidator, exibição de erros por código (401, 409, 422),
/// preservação de dados em caso de erro e loading indicator.
///
/// Validates: Requirements 1.1, 1.2, 1.3, 1.7, 1.8
class LoginScreen extends ConsumerStatefulWidget {
  const LoginScreen({super.key});

  @override
  ConsumerState<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends ConsumerState<LoginScreen> {
  final _emailController = TextEditingController();
  final _passwordController = TextEditingController();
  final _formKey = GlobalKey<FormState>();

  bool _obscurePassword = true;
  bool _isRegisterMode = false;
  late bool _rememberMe;

  /// Tracks whether the user has interacted with the field at least once
  /// so we only show inline validation after first interaction.
  bool _emailTouched = false;
  bool _passwordTouched = false;

  @override
  void initState() {
    super.initState();
    _rememberMe = ref.read(authProvider).rememberMe;
  }

  @override
  void dispose() {
    _emailController.dispose();
    _passwordController.dispose();
    super.dispose();
  }

  /// Determines if the submit button should be enabled.
  /// Disabled when fields are invalid or auth is loading.
  bool get _isSubmitEnabled {
    final emailResult =
        CredentialValidator.validateEmail(_emailController.text.trim());
    final passwordResult =
        CredentialValidator.validatePassword(_passwordController.text);
    return emailResult.isValid && passwordResult.isValid;
  }

  /// Submits the form for login or register based on current mode.
  Future<void> _handleSubmit() async {
    if (!_isSubmitEnabled) return;

    if (_isRegisterMode) {
      await ref.read(authProvider.notifier).register(
            email: _emailController.text.trim().toLowerCase(),
            password: _passwordController.text,
            rememberMe: _rememberMe,
          );
    } else {
      await ref.read(authProvider.notifier).login(
            email: _emailController.text.trim().toLowerCase(),
            password: _passwordController.text,
            rememberMe: _rememberMe,
          );
    }
  }

  /// Toggles between login and register modes.
  /// Preserves the form data (email/password) across mode changes.
  void _toggleMode() {
    setState(() {
      _isRegisterMode = !_isRegisterMode;
      _emailTouched = false;
      _passwordTouched = false;
    });
  }

  /// Validates email using CredentialValidator for inline display.
  String? _validateEmail(String? value) {
    if (!_emailTouched) return null;
    final result =
        CredentialValidator.validateEmail(value?.trim() ?? '');
    return result.isValid ? null : result.errorMessage;
  }

  /// Validates password using CredentialValidator for inline display.
  String? _validatePassword(String? value) {
    if (!_passwordTouched) return null;
    final result = CredentialValidator.validatePassword(value ?? '');
    return result.isValid ? null : result.errorMessage;
  }

  @override
  Widget build(BuildContext context) {
    final authState = ref.watch(authProvider);

    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(24.0),
            child: Form(
              key: _formKey,
              autovalidateMode: AutovalidateMode.disabled,
              child: Column(
                mainAxisAlignment: MainAxisAlignment.center,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  // App icon
                  const Icon(
                    Icons.assistant,
                    size: 80,
                    color: Colors.teal,
                  ),
                  const SizedBox(height: 16),

                  // App name
                  Text(
                    'Hermione',
                    textAlign: TextAlign.center,
                    style: Theme.of(context).textTheme.headlineLarge?.copyWith(
                          fontWeight: FontWeight.bold,
                        ),
                  ),
                  const SizedBox(height: 8),

                  // Subtitle
                  Text(
                    'Sua assistente inteligente',
                    textAlign: TextAlign.center,
                    style: Theme.of(context).textTheme.bodyLarge?.copyWith(
                          color: Colors.grey,
                        ),
                  ),
                  const SizedBox(height: 48),

                  // Email field with inline validation
                  TextFormField(
                    controller: _emailController,
                    keyboardType: TextInputType.emailAddress,
                    autocorrect: false,
                    textInputAction: TextInputAction.next,
                    decoration: const InputDecoration(
                      labelText: 'Email',
                      prefixIcon: Icon(Icons.email_outlined),
                    ),
                    validator: _validateEmail,
                    onChanged: (_) {
                      if (!_emailTouched) {
                        setState(() => _emailTouched = true);
                      } else {
                        // Trigger rebuild to update submit button state
                        setState(() {});
                      }
                      // Re-validate the form field inline
                      _formKey.currentState?.validate();
                    },
                  ),
                  const SizedBox(height: 16),

                  // Password field with inline validation
                  TextFormField(
                    controller: _passwordController,
                    obscureText: _obscurePassword,
                    textInputAction: TextInputAction.done,
                    decoration: InputDecoration(
                      labelText: 'Senha',
                      prefixIcon: const Icon(Icons.lock_outlined),
                      suffixIcon: IconButton(
                        icon: Icon(
                          _obscurePassword
                              ? Icons.visibility_off
                              : Icons.visibility,
                        ),
                        onPressed: () {
                          setState(() {
                            _obscurePassword = !_obscurePassword;
                          });
                        },
                      ),
                    ),
                    validator: _validatePassword,
                    onChanged: (_) {
                      if (!_passwordTouched) {
                        setState(() => _passwordTouched = true);
                      } else {
                        setState(() {});
                      }
                      _formKey.currentState?.validate();
                    },
                    onFieldSubmitted: (_) {
                      if (_isSubmitEnabled && !authState.isLoading) {
                        _handleSubmit();
                      }
                    },
                  ),
                  const SizedBox(height: 8),

                  // Remember login checkbox
                  CheckboxListTile(
                    key: const Key('remember_me_checkbox'),
                    value: _rememberMe,
                    onChanged: authState.isLoading
                        ? null
                        : (value) {
                            setState(() {
                              _rememberMe = value ?? true;
                            });
                          },
                    title: const Text(
                      'Lembrar meu login',
                      style: TextStyle(fontSize: 14),
                    ),
                    controlAffinity: ListTileControlAffinity.leading,
                    contentPadding: EdgeInsets.zero,
                    dense: true,
                    activeColor: Colors.teal,
                    checkColor: Colors.white,
                  ),
                  const SizedBox(height: 8),

                  // Error message from AuthProvider (401, 409, 422 errors)
                  if (authState.error != null && authState.error!.isNotEmpty)
                    Container(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 12,
                        vertical: 10,
                      ),
                      decoration: BoxDecoration(
                        color: Colors.red.shade900.withOpacity(0.3),
                        borderRadius: BorderRadius.circular(8),
                        border: Border.all(
                          color: Colors.red.shade700.withOpacity(0.5),
                        ),
                      ),
                      child: Row(
                        children: [
                          Icon(
                            Icons.error_outline,
                            color: Colors.red.shade300,
                            size: 20,
                          ),
                          const SizedBox(width: 8),
                          Expanded(
                            child: Text(
                              authState.error!,
                              style: TextStyle(
                                color: Colors.red.shade300,
                                fontSize: 13,
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),

                  const SizedBox(height: 24),

                  // Submit button with loading indicator
                  FilledButton(
                    onPressed: authState.isLoading || !_isSubmitEnabled
                        ? null
                        : _handleSubmit,
                    child: authState.isLoading
                        ? const SizedBox(
                            height: 20,
                            width: 20,
                            child: CircularProgressIndicator(
                              strokeWidth: 2,
                              color: Colors.white,
                            ),
                          )
                        : Text(_isRegisterMode ? 'Criar Conta' : 'Entrar'),
                  ),
                  const SizedBox(height: 16),

                  // Toggle between Login and Register
                  TextButton(
                    onPressed: authState.isLoading ? null : _toggleMode,
                    child: Text(
                      _isRegisterMode
                          ? 'Já tem uma conta? Entrar'
                          : 'Não tem conta? Criar conta',
                      style: const TextStyle(color: Colors.tealAccent),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
