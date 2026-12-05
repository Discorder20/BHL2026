# BHL2026

## Prerequisites

### Install `uv`
Run the following command in your terminal to install `uv`:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

## Project Description

This project is a solution for any crisis situation in which closed ai models, requiring internet access are not available. The system is geared towards office workers, and more specifically polish public sevants who deal with office work on the daily. Since the system is geared towards non technical users accessibility and ease of use are the primary focus.

### Downloader

Our project is a desktop appication that when run fo the first time, detects the hardware specs of the machine its installed on and downloads an open source local language model that is able to run on this machine. After installation the user has access to a chat interface, allowing them to ask qustions, perform tasks using external tools and browse previous conversations.

### Specialised agents

When the user asks for a specific task to be performed a specialised agent that can perform this task is run. The task we handle are:

- answering questions based on documents, with citations to those documents (RAG system)
- creating reports, graphs, summaries in Microsoft Excel
- validating whether diffeent office forms are filled out correctly based some norms and documents

### Tool usage
The system supports the usage of Microsoft Office products such as Excel and Word with an MCP server.

### Air integration
The system implements the ACP - agent client protocol and is able to be used from JetBrains IDEs.

### Desktop application

The desktop application is made to be intuitive and accessible, following WCAG 2 norms. It allows users to drag and drop files, switch between conversations.