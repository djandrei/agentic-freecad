// SPDX-License-Identifier: LGPL-2.1-or-later

#pragma once

#include <QDialog>

#include <Mod/Agentic/AgenticGlobal.h>

class QLabel;
class QLineEdit;
class QPushButton;
class QTreeWidget;

namespace Agentic
{

/// The viewer's window for the HTTP transport's access tokens: lists them
/// (label, masked value, creation time), adds and deletes them, and copies a
/// token or its `claude mcp add` line to the clipboard.
///
/// It is non-modal on purpose: DialogGuard closes modal dialogs in agent mode,
/// and a modal loop would serve agent requests from a nested event loop. For
/// the same reason Delete asks no confirmation.
class AgenticGuiExport TokenDialog: public QDialog
{
    Q_OBJECT

public:
    explicit TokenDialog(QWidget* parent = nullptr);

    /// Shows the one token window, creating it on first use.
    static void showWindow(QWidget* parent);

private:
    void refresh();
    void updateButtons();
    int selectedId() const;
    void addToken();
    void deleteToken();
    void copyToken();
    void copyCommand();

    QTreeWidget* list {nullptr};
    QLineEdit* labelEdit {nullptr};
    QPushButton* addButton {nullptr};
    QPushButton* copyButton {nullptr};
    QPushButton* copyCommandButton {nullptr};
    QPushButton* deleteButton {nullptr};
    QLabel* warning {nullptr};
};

}  // namespace Agentic
